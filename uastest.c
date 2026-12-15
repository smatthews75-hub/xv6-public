// uastest: program uji proyek UAS double indirect.
// Dipanggil oleh grade.py:  uastest <test> <NDIRECT> <NSINGLE>
//   test: 1 2 3 4 5 6 7w 7v
// Output dibaca grade.py, formatnya:
//   UAS t=<test> INFO ...
//   UAS t=<test> PASS | FAIL <alasan>
//   UAS t=<test> END
// Jangan ubah file ini: nilai akhir dihitung dosen dengan salinan resmi.
#include "types.h"
#include "stat.h"
#include "user.h"
#include "fcntl.h"

#define BS 512
#define PER 128            // alamat per blok daftar (512 / 4)

char wbuf[BS], rbuf[BS];
int D, S;                  // jumlah direct dan single indirect sesuai varian
char *T;                   // nama test

// isi blok ke-k: 4 byte pertama = k, 4 byte berikut = tag, sisanya pola dari k
static void
fill(int k, int tag)
{
  int i;
  ((int*)wbuf)[0] = k;
  ((int*)wbuf)[1] = tag;
  for(i = 8; i < BS; i++)
    wbuf[i] = (char)((k * 31 + i * 7 + tag) & 0xff);
}

// cetak posisi bagian ke-k di struktur inode varian ini
static void
where(int k)
{
  int j;
  if(k < D){
    printf(1, "addrs[%d] (direct)", k);
    return;
  }
  j = k - D;
  if(j < S * PER){
    printf(1, "single indirect #%d entri %d", j / PER, j % PER);
    return;
  }
  j -= S * PER;
  printf(1, "double indirect L1[%d] L2[%d]", j / PER, j % PER);
}

static void
fail_at(char *what, int k)
{
  printf(1, "UAS t=%s FAIL %s di bagian %d = ", T, what, k);
  where(k);
  printf(1, "\n");
}

// tulis n blok ke path; 0 kalau sukses
static int
wr(char *path, int n, int tag)
{
  int fd, k;
  unlink(path);
  fd = open(path, O_CREATE | O_RDWR);
  if(fd < 0){
    printf(1, "UAS t=%s FAIL open %s gagal\n", T, path);
    return -1;
  }
  for(k = 0; k < n; k++){
    fill(k, tag);
    if(write(fd, wbuf, BS) != BS){
      fail_at("write gagal", k);
      close(fd);
      return -1;
    }
    if(k > 0 && k % 1000 == 0)
      printf(1, "UAS t=%s INFO %d blok tertulis\n", T, k);
  }
  close(fd);
  return 0;
}

// baca balik n blok dan bandingkan; 0 kalau sukses
static int
vr(char *path, int n, int tag)
{
  int fd, k, r, i, got;
  struct stat st;
  fd = open(path, O_RDONLY);
  if(fd < 0){
    printf(1, "UAS t=%s FAIL open %s untuk dibaca gagal\n", T, path);
    return -1;
  }
  if(fstat(fd, &st) < 0 || st.size != (uint)n * BS){
    printf(1, "UAS t=%s FAIL ukuran file %d, seharusnya %d\n", T, st.size, n * BS);
    close(fd);
    return -1;
  }
  for(k = 0; k < n; k++){
    r = read(fd, rbuf, BS);
    if(r != BS){
      printf(1, "UAS t=%s FAIL read cuma %d byte di bagian %d\n", T, r, k);
      close(fd);
      return -1;
    }
    if(k > 0 && k % 1000 == 0)
      printf(1, "UAS t=%s INFO %d blok terbaca\n", T, k);
    fill(k, tag);
    for(i = 0; i < BS; i++)
      if(rbuf[i] != wbuf[i])
        break;
    if(i < BS){
      got = ((int*)rbuf)[0];
      if(i < 4 && ((int*)rbuf)[1] == tag && got >= 0 && got < n){
        fail_at("isi salah", k);
        printf(1, "UAS t=%s INFO bagian %d berisi data bagian %d (", T, k, got);
        where(got);
        printf(1, ")\n");
      } else if(i < 8 && ((int*)rbuf)[0] == 0 && ((int*)rbuf)[1] == 0){
        fail_at("isi kosong (nol)", k);
      } else {
        fail_at("isi salah", k);
      }
      close(fd);
      return -1;
    }
  }
  r = read(fd, rbuf, BS);
  close(fd);
  if(r != 0){
    printf(1, "UAS t=%s FAIL read setelah akhir file mengembalikan %d, seharusnya 0\n", T, r);
    return -1;
  }
  return 0;
}

static void
roundtrip(char *path, int n, int tag)
{
  printf(1, "UAS t=%s INFO tulis lalu baca %d blok\n", T, n);
  if(wr(path, n, tag) == 0 && vr(path, n, tag) == 0)
    printf(1, "UAS t=%s PASS\n", T);
  unlink(path);
}

static void
maxtest(void)
{
  int fd, k, expect;
  expect = D + S * PER + PER * PER;
  printf(1, "UAS t=%s INFO MAXFILE varian ini = %d blok\n", T, expect);
  unlink("/uasmax");
  fd = open("/uasmax", O_CREATE | O_RDWR);
  if(fd < 0){
    printf(1, "UAS t=%s FAIL open gagal\n", T);
    return;
  }
  for(k = 0; k < expect + 10; k++){
    fill(k, 5);
    if(write(fd, wbuf, BS) != BS)
      break;
    if(k > 0 && k % 2000 == 0)
      printf(1, "UAS t=%s INFO %d blok tertulis\n", T, k);
  }
  close(fd);
  printf(1, "UAS t=%s INFO write pertama yang ditolak: bagian %d\n", T, k);
  if(k == expect)
    printf(1, "UAS t=%s PASS\n", T);
  else if(k > expect)
    printf(1, "UAS t=%s FAIL file bisa melebihi MAXFILE (%d blok tertulis, batas %d)\n", T, k, expect);
  else
    printf(1, "UAS t=%s FAIL hanya %d blok yang bisa ditulis, seharusnya %d\n", T, k, expect);
  if(unlink("/uasmax") < 0)
    printf(1, "UAS t=%s INFO unlink /uasmax gagal\n", T);
}

int
main(int argc, char *argv[])
{
  if(argc != 4){
    printf(1, "pakai: uastest <test> <NDIRECT> <NSINGLE>\n");
    exit();
  }
  T = argv[1];
  D = atoi(argv[2]);
  S = atoi(argv[3]);

  if(strcmp(T, "1") == 0)
    roundtrip("/uas1", 8, 1);
  else if(strcmp(T, "2") == 0)
    roundtrip("/uas2", 100, 2);
  else if(strcmp(T, "3") == 0)
    roundtrip("/uas3", D + S * PER + 2 * PER + 3, 3);    // lewat semua single, 2 L2 penuh, masuk L2 ketiga
  else if(strcmp(T, "4") == 0)
    roundtrip("/uas4", 2000, 4);
  else if(strcmp(T, "5") == 0)
    maxtest();
  else if(strcmp(T, "6") == 0){
    // grade.py membandingkan bitmap disk sebelum dan sesudah test ini
    if(wr("/uasbig", 3000, 6) == 0){
      if(unlink("/uasbig") < 0)
        printf(1, "UAS t=%s FAIL unlink gagal\n", T);
      else
        printf(1, "UAS t=%s INFO file 3000 blok dibuat lalu dihapus\n", T);
    }
  }
  else if(strcmp(T, "7w") == 0){
    if(wr("/uaspersist", 600, 7) == 0)
      printf(1, "UAS t=%s INFO 600 blok tertulis, siap reboot\n", T);
  }
  else if(strcmp(T, "7v") == 0){
    if(vr("/uaspersist", 600, 7) == 0)
      printf(1, "UAS t=%s PASS\n", T);
    unlink("/uaspersist");
  }
  else
    printf(1, "UAS t=%s FAIL test tidak dikenal\n", T);

  printf(1, "UAS t=%s END\n", T);
  exit();
}
