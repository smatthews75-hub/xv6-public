#!/usr/bin/env python3
"""Grader proyek UAS: double indirect block di xv6.

Pakai (dari root repo xv6, di Linux/WSL):
    python3 grade.py              # build ulang lalu jalankan semua test
    python3 grade.py --test 3     # hanya test 3 (lebih cepat saat debugging)
    python3 grade.py --no-build   # pakai hasil build terakhir

Spesifikasi: 11 direct + 1 single indirect + 1 double indirect.
Jangan ubah file ini: nilai akhir dihitung dosen dengan salinan resmi.
"""
import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time

BSIZE = 512
PER = 128
IDLE = 45                     # detik tanpa keluaran sebelum dianggap hang
D, S = 11, 1                  # spesifikasi: 11 direct, 1 single indirect, 1 double indirect

#        id   nama                                   bobot  timeout (detik)
TESTS = [("1", "File kecil (8 blok)",                  10,    90),
         ("2", "File 100 blok",                        10,    90),
         ("3", "Batas single -> double indirect",      20,   180),
         ("4", "File besar (2000 blok)",               20,   300),
         ("5", "Ukuran maksimum = MAXFILE",            15,  1200),
         ("6", "itrunc membebaskan semua blok",        15,   300),
         ("7", "Isi file tetap ada setelah reboot",    10,   300)]

PANIC_HINT = [
    ("bget: no buffers", "ada bread yang tidak diikuti brelse (buffer cache habis)"),
    ("log_write outside of trans", "bmap mengalokasikan blok saat membaca: isi blok daftar tidak tersimpan, cek log_write"),
    ("too big a transaction", "satu transaksi menulis terlalu banyak blok"),
    ("balloc: out of blocks", "disk penuh: FSSIZE terlalu kecil, atau blok bocor"),
    ("bmap: out of range", "indeks di bmap melewati batas"),
    ("freeing free block", "blok yang sama dibebaskan dua kali di itrunc"),
    ("ilock", "inode rusak: cek ukuran addrs di fs.h dan file.h"),
]

LOG = []


def log(s):
    LOG.append(s)


def say(s=""):
    print(s, flush=True)


# ------------------------------------------------------------------ QEMU
class Qemu:
    def __init__(self, fsimg):
        qemu = shutil.which("qemu-system-x86_64")
        if not qemu:
            sys.exit("qemu-system-x86_64 tidak ditemukan di PATH")
        self.p = subprocess.Popen(
            [qemu, "-nographic", "-cpu", "qemu64,+rdtscp", "-nic", "none",
             "-drive", "file=xv6.img,index=0,media=disk,format=raw",
             "-drive", "file=%s,index=1,media=disk,format=raw" % fsimg,
             "-smp", "1", "-m", "512", "-monitor", "none"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
        self.buf = ""
        self.lock = threading.Lock()
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        while True:
            try:
                b = os.read(self.p.stdout.fileno(), 4096)
            except OSError:
                break
            if not b:
                break
            with self.lock:
                self.buf += b.decode("utf-8", "replace").replace("\r", "")

    def text(self, since=0):
        with self.lock:
            return self.buf[since:]

    def wait(self, pattern, timeout, since=0, progress=None, idle=None):
        """Tunggu regex muncul. Hasil: ('ok'|'panic'|'timeout'|'hang'|'exit', teks).
        idle: kalau tidak ada keluaran baru selama sekian detik, anggap hang."""
        end = time.time() + timeout
        rx = re.compile(pattern)
        shown = since
        last_len, last_t = -1, time.time()
        while time.time() < end:
            t = self.text(since)
            if len(t) != last_len:
                last_len, last_t = len(t), time.time()
            elif idle and time.time() - last_t > idle:
                return "hang", t
            if progress:
                for line in self.text(shown).splitlines(True):
                    if line.endswith("\n"):
                        progress(line.rstrip("\n"))
                        shown += len(line)
                    else:
                        break
            if rx.search(t):
                return "ok", t
            if "panic" in t:
                time.sleep(0.5)
                return "panic", self.text(since)
            if self.p.poll() is not None:
                return "exit", t
            time.sleep(0.2)
        return "timeout", self.text(since)

    def send(self, s):
        self.p.stdin.write(s.encode())
        self.p.stdin.flush()

    def boot(self):
        st, _ = self.wait(r"\$ ", 60)
        if st != "ok":
            return False, self.text()
        time.sleep(0.3)
        return True, ""

    def kill(self):
        try:
            self.p.kill()
            self.p.wait(timeout=5)
        except Exception:
            pass


# ------------------------------------------------------------------ disk
def used_blocks(img):
    """Hitung blok yang terpakai menurut bitmap di image."""
    with open(img, "rb") as f:
        f.seek(BSIZE)
        size, nblocks, ninodes, nlog, logstart, inodestart, bmapstart = struct.unpack("<7I", f.read(28))
        f.seek(bmapstart * BSIZE)
        bm = f.read(((size + BSIZE * 8 - 1) // (BSIZE * 8)) * BSIZE)
    used = 0
    for b in range(size):
        if bm[b // 8] & (1 << (b % 8)):
            used += 1
    return used


# ------------------------------------------------------------------ util
def hint_for(text):
    for key, h in PANIC_HINT:
        if key in text:
            return h
    return None


def panic_line(text):
    for line in text.splitlines():
        if "panic" in line:
            return line.strip()
    return "panic"


def uas_lines(text, tid):
    return [l.strip() for l in text.splitlines() if l.strip().startswith("UAS t=%s " % tid)]


def run_cmd(q, cmd, tid, timeout, live):
    since = len(q.text())
    q.send(cmd + "\n")
    prog = (lambda l: say("      " + l)) if live else None
    st, t = q.wait(r"UAS t=%s END" % re.escape(tid), timeout, since, prog, idle=IDLE)
    log("$ %s\n%s\n[status: %s]\n" % (cmd, t, st))
    return st, t


def verdict(st, text, tid):
    """Ubah keluaran menjadi (lulus?, pesan)."""
    if st == "panic":
        pl = panic_line(text)
        h = hint_for(text)
        return False, pl + (" -> " + h if h else "")
    if st == "hang":
        return False, ("tidak ada keluaran selama %d detik: kemungkinan deadlock "
                       "(bread pada blok yang belum di-brelse) atau loop tak berujung" % IDLE)
    if st == "timeout":
        return False, "tidak selesai dalam batas waktu (terlalu lambat)"
    if st == "exit":
        return False, "QEMU berhenti tiba-tiba"
    lines = uas_lines(text, tid)
    fails = [l for l in lines if " FAIL " in l]
    infos = [l for l in lines if " INFO " in l and ("berisi data" in l or "ditolak" in l)]
    if fails:
        msg = fails[0].split(" FAIL ", 1)[1]
        if infos:
            msg += " | " + infos[0].split(" INFO ", 1)[1]
        return False, msg
    if any(l.endswith(" PASS") for l in lines):
        return True, ""
    return False, "tidak ada hasil PASS"


# ------------------------------------------------------------------ test
def run_test(tid, D, S, pristine, timeout, live):
    work = os.path.join(TMP, "fs-%s.img" % tid)
    shutil.copy(pristine, work)

    if tid in ("1", "2", "3", "4", "5"):
        q = Qemu(work)
        ok, t = q.boot()
        if not ok:
            q.kill()
            log(t)
            return False, "xv6 tidak berhasil boot (lihat grade.log)"
        st, t = run_cmd(q, "uastest %s %d %d" % (tid, D, S), tid, timeout, live)
        q.kill()
        return verdict(st, t, tid)

    if tid == "6":
        before = used_blocks(work)
        q = Qemu(work)
        ok, t = q.boot()
        if not ok:
            q.kill()
            return False, "xv6 tidak berhasil boot"
        st, t = run_cmd(q, "uastest 6 %d %d" % (D, S), "6", timeout, live)
        q.kill()
        if st != "ok":
            return verdict(st, t, "6")
        fails = [l for l in uas_lines(t, "6") if " FAIL " in l]
        if fails:
            return False, fails[0].split(" FAIL ", 1)[1]
        after = used_blocks(work)
        leak = after - before
        log("[test 6] blok terpakai sebelum %d, sesudah %d, selisih %d\n" % (before, after, leak))
        if leak == 0:
            return True, ""
        n = 3000
        dbl = n - D - S * PER
        nl2 = (dbl + PER - 1) // PER
        if leak == nl2 + 1:
            why = "blok daftar double indirect (1 L1 + %d L2) belum dibebaskan" % nl2
        elif leak == nl2:
            why = "blok-blok L2 double indirect belum dibebaskan"
        elif leak == 1:
            why = "blok L1 double indirect belum dibebaskan"
        elif leak >= dbl:
            why = "blok data di wilayah double indirect belum dibebaskan"
        elif leak == S:
            why = "blok single indirect belum dibebaskan"
        else:
            why = "cek itrunc, atau entri blok daftar yang hilang karena log_write terlewat di bmap"
        return False, "%d blok tidak dibebaskan setelah file dihapus: %s" % (leak, why)

    if tid == "7":
        q = Qemu(work)
        ok, t = q.boot()
        if not ok:
            q.kill()
            return False, "xv6 tidak berhasil boot"
        st, t = run_cmd(q, "uastest 7w %d %d" % (D, S), "7w", timeout, live)
        q.kill()                      # matikan mendadak, seperti listrik padam
        if st != "ok":
            return verdict(st, t, "7w")
        fails = [l for l in uas_lines(t, "7w") if " FAIL " in l]
        if fails:
            return False, "(sebelum reboot) " + fails[0].split(" FAIL ", 1)[1]
        q = Qemu(work)
        ok, t = q.boot()
        if not ok:
            q.kill()
            return False, "xv6 tidak berhasil boot setelah reboot"
        st, t = run_cmd(q, "uastest 7v %d %d" % (D, S), "7v", timeout, live)
        q.kill()
        good, msg = verdict(st, t, "7v")
        return good, msg if good else "(setelah reboot) " + msg


# ------------------------------------------------------------------ main
def precheck():
    warn = []
    try:
        mk = open("Makefile").read()
        if "_uastest" not in mk:
            sys.exit("Tambahkan _uastest ke UPROGS di Makefile dulu.")
    except OSError:
        sys.exit("Jalankan grade.py dari root repo xv6 (folder yang berisi Makefile).")
    try:
        m = re.search(r"#define\s+FSSIZE\s+(\d+)", open("param.h").read())
        if m and int(m.group(1)) < 20000:
            warn.append("FSSIZE di param.h = %s; test 4-7 butuh minimal 20000." % m.group(1))
    except OSError:
        pass
    try:
        fsh = open("fs.h").read()
        m = re.search(r"#define\s+NDIRECT\s+(\d+)", fsh)
        if m and int(m.group(1)) != D:
            warn.append("NDIRECT di fs.h = %s, seharusnya %d (lihat Langkah 1)." % (m.group(1), D))
    except OSError:
        pass
    return warn


def build():
    say("Build ulang xv6 ...")
    # make clean dulu dan terpisah: aturan clean di Makefile xv6 menghapus *.log
    subprocess.run(["make", "clean"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open("grade-build.log", "w") as f:
        r = subprocess.run(["make", "CPUS=1", "xv6.img", "fs.img"], stdout=f, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        tail = open("grade-build.log").read().splitlines()[-25:]
        say("\n".join(tail))
        say("\nBUILD GAGAL. Lihat grade-build.log.  NILAI: 0 / 100")
        sys.exit(1)


def main():
    global TMP
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", help="jalankan satu test saja (1-7)")
    ap.add_argument("--no-build", action="store_true", help="jangan build ulang")
    ap.add_argument("-v", "--verbose", action="store_true", help="tampilkan keluaran uastest saat berjalan")
    a = ap.parse_args()

    maxfile = D + S * PER + PER * PER
    say("=" * 64)
    say("Proyek UAS: double indirect")
    say("  %d direct + %d single indirect + 1 double indirect" % (D, S))
    say("  MAXFILE = %d + 128 + 128 x 128 = %d blok" % (D, maxfile))
    say("=" * 64)
    for w in precheck():
        say("PERINGATAN: " + w)

    if not a.no_build:
        build()
    if not (os.path.exists("fs.img") and os.path.exists("xv6.img")):
        sys.exit("fs.img / xv6.img belum ada. Jalankan tanpa --no-build.")

    TMP = tempfile.mkdtemp(prefix="uasgrade-")
    pristine = os.path.join(TMP, "fs-pristine.img")
    shutil.copy("fs.img", pristine)

    todo = [t for t in TESTS if not a.test or t[0] == a.test]
    if not todo:
        sys.exit("test tidak dikenal: %s" % a.test)
    total = 0
    results = []
    for tid, nama, bobot, tmo in todo:
        say("\n[%s] %s ..." % (tid, nama))
        t0 = time.time()
        good, msg = run_test(tid, D, S, pristine, tmo, a.verbose)
        dt = time.time() - t0
        pts = bobot if good else 0
        total += pts
        results.append((tid, nama, bobot, pts, msg, dt))
        say("    %s  (%.0f detik)%s" % ("PASS" if good else "FAIL", dt, "" if good else "\n    -> " + msg))

    shutil.rmtree(TMP, ignore_errors=True)
    with open("grade.log", "w") as f:
        f.write("\n".join(LOG))

    say("\n" + "=" * 64)
    for tid, nama, bobot, pts, msg, dt in results:
        say("  %-4s %s. %-38s %3d / %d" % ("PASS" if pts else "FAIL", tid, nama, pts, bobot))
    full = sum(t[2] for t in todo)
    say("-" * 64)
    say("  NILAI: %d / %d%s" % (total, full, "" if full == 100 else "  (hanya sebagian test)"))
    say("=" * 64)
    say("Keluaran lengkap tiap test ada di grade.log")


if __name__ == "__main__":
    main()
