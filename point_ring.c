/* Optional element handler for the point-based firmware. No map inputs.
 * Use its binary image and homography to check the opening. Steering stays
 * on the native normal-offset candidates and the native arc-length preview. */
#include "zf_common_headfile.h"
extern motor1 motor_l,motor_r;
static int side;
int ring_hold;
static int left[TRACK_H],right[TRACK_H];
static int valid[TRACK_H][2];

static int sample(int x,int y)
{
    MidPoint q;
    if (!ground_to_raw((MidPoint){(float)x,(float)y},&q) ||
        q.x<4 || q.x>=TRACK_W-4 || q.y<0 || q.y>=TRACK_H) return -1;
    return track_white((int)q.x,(int)q.y);
}

static void probe(int y)
{
    int l=MID_ORIGIN_X,r=MID_ORIGIN_X;
    while(l>0 && sample(l,y)>0) --l;
    while(r<TRACK_W-1 && sample(r,y)>0) ++r;
    left[y]=l;right[y]=r;
    valid[y][0]=sample(l,y)==0;
    valid[y][1]=sample(r,y)==0;
}
static int normal(int y){
    int w=right[y]-left[y];
    return valid[y][0] && valid[y][1] && w>=30 && w<=44;
}
static int opening(int dir)
{
    int base=dir>0?left[94]:right[94],wide=0,narrow=0,ahead=0;
    if(abs(base-(int)MID_ORIGIN_X+19*dir)>13)return 0;
    for(int y=100;y>=30;y-=2){
        int outer=dir>0?left[y]:right[y];
        if(abs(outer-base)>7)return 0;
        if(right[y]-left[y]>=53){++wide;narrow=0;if(y<=80)ahead=1;}
        else if(wide>=5 && ahead && normal(y) && ++narrow>=4)return 1;
    }
    return 0;
}
void point_ring_update(void)
{
    static int candidate,votes,opened,exit_gap;
    static int32 l0,r0,exit_at;
    const int per_rad=1248; /* 8000 ticks/m, 0.156 m track */
    ring_hold=0;
    if(!side)huandao_stage=1;
    for(int y=100;y>=30;y-=2)probe(y);
    if(!side){
        int dir=road_type.Cross || road_type.banmaxian ? 0 :
                opening(1) ? 1 : opening(-1) ? -1 : 0;
        votes=dir && dir==candidate ? votes+1 : 1;
        candidate=dir;
        if(!dir || votes<2)return;
        side=dir;votes=opened=exit_gap=0;
        l0=motor_l.total_encoder;r0=motor_r.total_encoder;
        huandao_stage=2;
    }
    int dl=motor_l.total_encoder-l0,dr=motor_r.total_encoder-r0;
    int turn=side*(dl-dr),travel=(dl+dr)/2;
    if(travel>12*8000 || turn < -per_rad || turn>10*per_rad ||
       (huandao_stage==2 && travel>2*8000)){
        side=0;huandao_stage=1;return;
    }
    int clear=0,wide=0,exitSeen=0;
    for(int y=90;y<=98;y+=2){
        wide+=right[y]-left[y]>=48;
        clear+=normal(y);
        int edge=side>0?left[y]:right[y];
        if(valid[y][side<0] && side*(edge-(int)MID_ORIGIN_X)+19>=-6)++exitSeen;
    }
    if(huandao_stage==2){
        if(wide>=3)opened=1;
        if(opened && clear>=3)huandao_stage=3;
    }
    if(huandao_stage==3 && turn>per_rad)huandao_stage=4;
    if(huandao_stage==4 && turn>42*per_rad/10)huandao_stage=5;
    if(huandao_stage==5){
        if(wide>=3 && exitSeen<2)exit_gap=1;
        if(exit_gap && turn>57*per_rad/10 && exitSeen>=3){huandao_stage=6;exit_at=travel;}
    }
    if(huandao_stage==6 && clear>=3 && normal(74) &&
       abs(left[94]+right[94]-left[74]-right[74])<=8){
        side=0;huandao_stage=1;return;
    }
    /* Reject a switch to the straight branch when the island edge
     * disappears. Carry the last valid inner path for a bounded distance. */
    static MidPath last_inner;
    static int last_at, last_stage, last_source;
    if(last_stage!=huandao_stage){
        if(huandao_stage<5)last_inner.n=0;
        last_stage=huandao_stage;
    }
    if(huandao_stage==4){
        if(angle_valid && side*angle>.24f){last_inner=vision.mid.path;last_at=travel;last_source=vision.mid.source;}
        return;
    }
    int inner=huandao_stage==3 || huandao_stage==5;
    int choice=inner ? side>0 : side<0;
    MidPath *path=&vision.mid.candidate[choice];
    int available=path->n>=8 && !vision.mid.held_frames;
    if(available){
        vision.mid.source=(uint8)(choice+1);
        vision.mid.path=*path;
        transfer_error_to_angle();
    }
    if(!inner && !(huandao_stage==6 && (travel-exit_at<1600 || !angle_valid)))return;
    if(last_inner.n && travel>=last_at && travel-last_at<6400 &&
       (!angle_valid || side*angle<(inner?.12f:0.f))){
        ring_hold=1;
        vision.mid.path=last_inner;
        vision.mid.source=(uint8)last_source;
        transfer_error_to_angle();
    }else if(inner && angle_valid && !vision.mid.held_frames && preview_actual>=20 && side*angle>.24f){
        last_source=vision.mid.source;
        last_inner=vision.mid.path;
        last_at=travel;
    }
}
