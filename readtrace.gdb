set arch i386:x86-64
target remote localhost:26000

# simbol kernel
symbol-file kernel

# $p = proc yang sedang berjalan (proc adalah variabel __thread di %fs:(-8), lihat vm.c).
define hook-stop
  set $p = *(struct proc **)($fs_base - 8)
end

# Semua breakpoint hanya berhenti untuk proses "readblk".

# 1: fileread, sebelum readi dipanggil (sekali per read)
break file.c:107 if (*(struct proc **)($fs_base - 8))->name[0] == 'r' && (*(struct proc **)($fs_base - 8))->name[4] == 'b'

# 2: bread, sesudah bget: blok sudah ada di buffer cache atau belum?
#    $_any_caller_is: hanya bread yang dipanggil dari jalur read (bukan dari open)
break bio.c:102 if $_any_caller_is("fileread", 2) && (*(struct proc **)($fs_base - 8))->name[0] == 'r' && (*(struct proc **)($fs_base - 8))->name[4] == 'b'

# 3: readi, sesudah bread, tepat sebelum memmove (sekali per blok)
break fs.c:446 if ip->type == 2 && (*(struct proc **)($fs_base - 8))->name[0] == 'r' && (*(struct proc **)($fs_base - 8))->name[4] == 'b'
