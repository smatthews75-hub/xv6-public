// readblk: baca /blk.txt dengan lima read untuk lab Week 12.
// Jalankan mkblk dulu.
#include "types.h"
#include "stat.h"
#include "user.h"
#include "fcntl.h"

char buf[1000];

static void
report(int k, int off, int n)
{
  int i, a = 0, b = 0, c = 0;

  for(i = 0; i < n; i++){
    if(buf[i] == 'A') a++;
    else if(buf[i] == 'B') b++;
    else if(buf[i] == 'C') c++;
  }
  printf(1, "read #%d: off %d, n = %d  (A:%d B:%d C:%d)", k, off, n, a, b, c);
  if(n > 0 && n <= 8){
    printf(1, "  buf = [");
    for(i = 0; i < n; i++)
      printf(1, "%c", buf[i]);
    printf(1, "]");
  }
  printf(1, "\n");
}

int
main(void)
{
  int want[5] = {510, 5, 5, 1000, 5};
  int fd, n, k, off = 0;

  fd = open("/blk.txt", O_RDONLY);
  if(fd < 0){
    printf(2, "readblk: /blk.txt belum ada (jalankan mkblk dulu)\n");
    exit();
  }
  printf(1, "readblk: fd = %d\n", fd);

  for(k = 0; k < 5; k++){
    n = read(fd, buf, want[k]);
    report(k + 1, off, n);
    if(n > 0)
      off += n;
  }
  close(fd);
  exit();
}
