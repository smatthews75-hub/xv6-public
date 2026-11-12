// mkblk: buat /blk.txt untuk lab Week 12.
//   /blk.txt = 1300 byte: 512 x 'A', 512 x 'B', 276 x 'C'
//   /pad.txt ditulis selang-seling supaya blok /blk.txt tidak bersebelahan di disk.
#include "types.h"
#include "stat.h"
#include "user.h"
#include "fcntl.h"

char blk[512];

static void
fill(char c, int n)
{
  int i;

  for(i = 0; i < n; i++)
    blk[i] = c;
}

int
main(void)
{
  int f, g;

  // xv6 tidak punya O_TRUNC: hapus dulu supaya ukurannya pasti 1300 byte
  unlink("/blk.txt");
  unlink("/pad.txt");
  f = open("/blk.txt", O_CREATE | O_WRONLY);
  g = open("/pad.txt", O_CREATE | O_WRONLY);
  if(f < 0 || g < 0){
    printf(2, "mkblk: gagal membuat file\n");
    exit();
  }

  fill('A', 512); write(f, blk, 512);
  fill('x', 512); write(g, blk, 512);
  fill('B', 512); write(f, blk, 512);
  fill('x', 512); write(g, blk, 512);
  fill('C', 276); write(f, blk, 276);

  close(f);
  close(g);
  printf(1, "mkblk: /blk.txt = 1300 byte (A x512, B x512, C x276)\n");
  exit();
}
