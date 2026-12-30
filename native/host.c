// The controller owns its static state for exactly one run.
#include <stdio.h>
#include <math.h>
#include <stdint.h>
#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#define dup _dup
#define fileno _fileno
#define fdopen _fdopen
#endif
#include "controller.h"
#ifdef LUCKY
#include "zf_common_headfile.h"
extern uint8 l_lose_value,r_lose_value,angle_line,preview_distance;
extern float speed_L,speed_R,TRACK_WIDTH,LOOKAHEAD_DIST;
vuint8 mt9v03x_finish_flag;
int enc[2],lab_pwm[2],direction[2];
uint8 start=1;
#ifdef POINT_VISION
float lab_yaw;
extern motor1 motor_l,motor_r;
static uint8_t bits[TRACK_W*TRACK_H];
#ifdef POINT_RING
void point_ring_update(void);
extern int ring_hold;
#endif
#endif
#endif
uint8_t mt9v03x_image[120][188];
int main(void) {
#ifdef _WIN32
    _setmode(_fileno(stdin),_O_BINARY);
    _setmode(_fileno(stdout),_O_BINARY);
#endif
    FILE *wire=fdopen(dup(fileno(stdout)),"wb");
    if(!wire) return 2;
#ifdef _WIN32
    freopen("NUL","w",stdout);
#else
    freopen("/dev/null","w",stdout);
#endif
#ifdef LUCKY
    camer_init();
#ifdef POINT_VISION
    Gyro_Init();
#endif
#endif
    float p[10];
    while(fread(p,sizeof p,1,stdin)==1) {
        int fresh=(int)p[0];
        if(fresh && fread(mt9v03x_image,sizeof mt9v03x_image,1,stdin)!=1) return 3;
        float v[14]={0};
#ifdef LUCKY
        enc[0]=(int)p[1]; enc[1]=-(int)p[2];
#ifdef POINT_VISION
        lab_yaw=p[3];
        image_tick_5ms();
#endif
        Encoder_Data_Get();
#ifndef POINT_VISION
        if(get_distance) annulus_s1+=Distance_Measure();
#endif
        TRACK_WIDTH=p[6]*100; LOOKAHEAD_DIST=p[7]*100;
        if(fresh) {
            preview_distance=(uint8)p[8];
            mt9v03x_finish_flag=1;
            image_process();
#ifdef POINT_RING
            point_ring_update();
#endif
        }
        speed_L=speed_R=p[4]*p[5]*0.005f;
        car_start();
        v[0]=direction[0]?lab_pwm[0]:-lab_pwm[0];
        v[1]=direction[1]?lab_pwm[1]:-lab_pwm[1];
        v[2]=angle; v[3]=flag.stop; v[4]=l_lose_value; v[5]=r_lose_value;
        v[6]=angle_line; v[7]=search_line_end; v[8]=reference_point;
        v[9]=road_type.Cross; v[10]=huandao_stage; v[11]=road_type.banmaxian;
        v[12]=annulus_s1; v[13]=MID_W;
#ifdef POINT_VISION
        /* Check_Out latches a flag, but this revision's car_start keeps driving. */
        v[3]=flag.stop && motor_l.target_speed==0 && motor_r.target_speed==0;
#ifdef POINT_RING
        v[13]=(float)ring_hold;
#endif
#endif
#else
        Input in={mt9v03x_image,fresh,(int)p[1],(int)p[2],.005f,p[3],p[4],p[5],p[6],p[7]};
        Output out={0};
        control(&in,&out);
        v[0]=out.left_pwm; v[1]=out.right_pwm; v[2]=out.angle_rad; v[3]=out.stop;
#endif
        if(fwrite(v,sizeof v,1,wire)!=1) return 4;
#ifdef LUCKY
        if(fresh) {
#ifdef POINT_VISION
            float info[10]={vision.mid.source,vision.mid.held_frames,vision.mid.path.n,
                angle_valid,preview_x,preview_y,preview_actual,preview_visible,flag.stop,vision.cross.phase};
            fwrite(info,sizeof info,1,wire);
            vision_layers(bits,0,0);
            for(int y=0;y<TRACK_H;y++) {
                const uint8_t *row=track_binary_row(y);
                for(int x=0;x<TRACK_W;x++) if(!bits[y*TRACK_W+x] && row[x])bits[y*TRACK_W+x]=32;
            }
            MidPoint marker;
            if(angle_valid && preview_visible && ground_to_raw((MidPoint){preview_x,preview_y},&marker)){
                int cx=(int)(marker.x+.5f),cy=(int)(marker.y+.5f);
                for(int dy=-4;dy<=4;dy++)for(int dx=-4;dx<=4;dx++){
                    int x=cx+dx,y=cy+dy,rr=dx*dx+dy*dy;
                    if((unsigned)x<TRACK_W && (unsigned)y<TRACK_H && (rr==0 || (rr>=6 && rr<=12)))
                        bits[y*TRACK_W+x]=33;
                }
            }
            fwrite(bits,1,sizeof bits,wire);
#else
            fwrite(ipm_image,1,sizeof ipm_image,wire);
            fwrite(l_line_x,1,120,wire); fwrite(r_line_x,1,120,wire);
            fwrite(m_line_x,1,120,wire);
#endif
        }
#endif
        if(fflush(wire)) return 5;
    }
    return 0;
}

