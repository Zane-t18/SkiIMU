// PC test for rowfmt.h: writes a fake run in the exact file layout to stdout.
#include <cstdio>
#include <cstdlib>
#include "../arduino/SkiIMU_RP2040/rowfmt.h"
int main() {
  printf("crc8_check=%02X\n", [](){uint8_t c=0; for(const char*p="123456789";*p;p++) c=crc8_update(c,*p); return c;}());
  printf("crc32_check=%08X\n", crc32_update(0,(const uint8_t*)"123456789",9));
  printf("# SESSION_START id=1001 fw=2.0 board=rp2040_thingplus rate_hz=100 acc_fs_g=16 gyr_fs_dps=2000 acc_dlpf_hz=23.9 gyr_dlpf_hz=23.9 baud=usb boot_ms=5\n");
  printf("# START_BY button\n# CAL none\n");
  printf("session_id,seq,t_ms,ax_g,ay_g,az_g,gx_dps,gy_dps,gz_dps,mx_uT,my_uT,mz_uT,temp_c,missed,cal,flags,crc\n");
  char line[256]; srand(1);
  for (uint32_t i = 0; i < 2000; i++) {
    float a[3], g[3], m[3];
    for (int k=0;k<3;k++){ a[k]=((rand()%65536)-32768)/2048.0f; g[k]=((rand()%65536)-32768)/16.4f; m[k]=((rand()%9000)-4500)*0.15f; }
    if (i==3){a[0]=-0.00002f; g[1]=-0.0001f;}
    bool ok = (i%97)!=5, magok = (i%31)!=7;
    if (i==10) printf("# MARK seq=10\n");
    size_t n = format_row(line,sizeof line,1001,i,i*10000u+ (i%7),ok,magok,a,g,m,29.53f,i/500,true,ok?(magok?0:2):1);
    fwrite(line,1,n,stdout);
  }
  printf("# SESSION_STOP id=1001 samples=2000 missed=3 error_rows=21 duration_ms=19990 max_work_us=900 interval_us=10000 reason=button_stop\n");
}
