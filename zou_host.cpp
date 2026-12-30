// Hardware and image buffer adapter. Includes are generated only in the build directory.
#include <cstdio>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <cassert>
#include <iostream>
#include <algorithm>
#include <vector>
#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#define dup _dup
#define fileno _fileno
#define fdopen _fdopen
#else
#include <unistd.h>
#endif
using namespace std;
using uint8=uint8_t;
using int16=int16_t;
using uchar=unsigned char;
constexpr int USED_COL=320,USED_ROW=240,RESULT_ROW=240,RESULT_COL=320;
constexpr int CV_8UC1=0;
#define CV_Assert(expr) assert(expr)
namespace cv {
struct Mat {
    int rows=240, cols=320;
    uint8_t data[240*320];
    int type() const {return CV_8UC1;}
    bool isContinuous() const {return true;}
    template<class T> const T* ptr(int row) const {return data+row*cols;}
};
}
using cv::Mat;
struct ClassifyResult {};
Mat grayImage,binaryImage;
uint8_t *p=binaryImage.data,*PerImg_ip_1[240][320],*PerImg_ip[240][320];
int pwm_fan=0;
constexpr int ENCODER_LEFT=0, ENCODER_RIGHT=1, GYRO_X_RAW=0,GYRO_Z_RAW=1;
int enc[2],imu_file_path[2]={0,1},imu_gyro_x,imu_gyro_z,gyro_sensor;
int encoder_get_count(int i){return enc[i];}
int imu_get_raw(int i){return i?gyro_sensor:0;}
#define gpio_set(...) ((void)0)
#define pwm_set_duty(...) ((void)0)
bool stop_requested=false;
void stop_car(){stop_requested=true;}
void speed_control(int16,int16,int,int);
#include "find_road.h"
#include "camera.inc"
#include "globals.inc"
#include "road.inc"
#include "control.inc"

static void init_board(){
    #include "init.inc"
    ImagePerspective1_Init();
    ImagePerspective2_Init();
    speed_control_reset();
}
static void evaluate(){
    do {
        #include "vision.inc"
    } while(false);
}
static uint8_t mapped[240][320];
static int16_t traces[3][240];
static void trace(int k,int points[][2],int n){
    for(int idx=0;idx<=min(n,999);++idx){
        int y=points[idx][0], x=points[idx][1];
        if(y>=0 && y<240 && x>=0 && x<320) traces[k][y]=int16_t(x);
    }
}
int main(){
#ifdef _WIN32
    _setmode(_fileno(stdin),_O_BINARY);
    _setmode(_fileno(stdout),_O_BINARY);
#endif
    FILE *wire=fdopen(dup(fileno(stdout)),"wb");
    if(!wire)return 2;
#ifdef _WIN32
    freopen("NUL","w",stdout);
#else
    freopen("/dev/null","w",stdout);
#endif
    init_board();
    float q[10];
    int threshold=0;
    while(fread(q,sizeof q,1,stdin)==1){
        const bool fresh=q[0]!=0;
        enc[0]=int(q[1]);enc[1]=-int(q[2]);
        gyro_sensor=clamp(int(round(-q[3]*180/PI*131)),-32768,32767);
        // Encoder callback operates on targets from the previous camera update.
        pit_callback_speed();
        if(fresh){
            if(fread(grayImage.data,sizeof grayImage.data,1,stdin)!=1)return 3;
            threshold=int(getStandardOtsuThreshold(grayImage));
            for(int k=0;k<320*240;k++)p[k]=grayImage.data[k]>threshold?255:0;
            kp=q[6];kd=q[7];gp=q[9];far_num=int(q[8]);
            fast_speed=max(1,int(round(q[4]*q[5]*.005)));
            mid_speed=max(1,int(round(fast_speed*.875)));
            barrier_speed=slow_speed=max(1,int(round(fast_speed*.75)));
            evaluate();
            for(int y=0;y<240;y++)for(int x=0;x<320;x++)mapped[y][x]=get_image_sum(y,x);
            memset(traces,-1,sizeof traces);
            trace(0,left_line,left_lenth);
            trace(1,right_line,right_lenth);
            int (*mid)[2]=line_chose?mid_line_from_right:mid_line_from_left;
            int len=line_chose?mid_lenth_right:mid_lenth_left;
            trace(2,mid,len);
            int far_idx=clamp(int(far_num*double(speed_true)/mid_speed),5,999);
            mid_y=len>5?mid[min(len,far_idx)][0]:-1;
        }
        float v[14]={pwm_left*(8000.f/9990),pwm_right*(8000.f/9990),float(error_raw*PI/180),
          float(stop_requested),float(left_raw_lose),float(right_raw_lose),float(mid_y),float(line_chose),
          float(threshold),0,float(circle_save),float(zebra_count),expect_gyro,float(out_road)};
        if(fwrite(v,sizeof v,1,wire)!=1)return 4;
        if(fresh){
            fwrite(mapped,sizeof mapped,1,wire);
            fwrite(traces,sizeof traces,1,wire);
        }
        if(fflush(wire))return 5;
    }
    return 0;
}
