/* Tangential roundabout, symmetric for both sides. Only IPM and encoder inputs.
 * Sign +1 = right. For a left ring the two measured edges are reflected. */
#include "motor.h"
extern motor1 motor_l, motor_r;
extern uint8 huandao_stage;
extern int lucky_in_view(int y,int x);

static int ring_side;
static int ring_outer(int row, int side)
{
    return side > 0 ? l_line_x[row] : 2*MID_W - r_line_x[row];
}

static int outer_visible(int row)
{
    int x = ring_side>0 ? l_line_x[row] : r_line_x[row];
    int found = ring_side>0 ? l_search_flag[row] : r_search_flag[row];
    return found && lucky_in_view(row,x) && lucky_in_view(row,x-ring_side);
}

/* Wheel slip can advance the turn estimate before the exit is visible.
 * Confirm the outside line near the steering target before handing over. */
static int exit_visible(void)
{
    int count=0;
    int preview=LIMIT_AB(MT9V03X_H-1-preview_distance,74,99);
    for (int y=preview-4; y<=preview+4; y+=2)
        if (outer_visible(y) && ring_outer(y,ring_side)+19 >= MID_W-4)
            ++count;
    return count>=3;
}

/* In a sharp bend a distant crossing may replace both near edges within
 * one frame. Reject the discontinuity briefly, until the close lane returns.
 * Stop detection always runs on the unmodified raw image. */
static void guard_bend(void)
{
    static int last_dx;
    static int32 last_l,last_r;
    /* At lower speeds the normal scan has time to recover. Holding the
     * preceding curvature can steer into the next lane at a crossing. */
    if (motor_l.encoder_speed+motor_r.encoder_speed<=240) { last_dx=0; return; }
    int row = LIMIT_AB((int)MT9V03X_H-1-preview_distance,74,99);
    int dx = (int)m_line_x[row] - MID_W;
    int w = (int)r_line_x[row] - l_line_x[row];
    int lost = !l_search_flag[row] || !r_search_flag[row] || w < 28 || w > 58;
    int32 distance = (motor_l.total_encoder-last_l + motor_r.total_encoder-last_r)/2;
    if (int_abs(last_dx)>13 && dx*last_dx<=int_abs(last_dx)*4 && lost &&
        distance>=0 && distance<8000) {
        for (int y=row-5;y<MT9V03X_H;++y)
            m_line_x[y]=(uint8)(MID_W + last_dx);
        return;
    }
    last_l=motor_l.total_encoder;
    last_r=motor_r.total_encoder;
    last_dx=LIMIT_AB(dx,-17,17);
    /* Above 3 m/s reduce early corner cutting. Move the effective target
     * about 60 mm nearer only if the offset grows towards the far field.
     * Keep the measured edge arrays and raw stop check independent. */
    const int closer=5;
    if (int_abs(dx)<17) {
        for (int y=70;y<MT9V03X_H-closer;++y) {
            int shift=(int)m_line_x[y+closer]-m_line_x[y];
            if (int_abs(shift)<=8 && shift*dx<0) m_line_x[y]=m_line_x[y+closer];
        }
    }
}

/* Require a unilateral opening followed by a narrow island nose.
 * A normal bend moves both edges. A crossing opens both sides. */
static int ring_open(int side)
{
    int base = ring_outer(94,side), wide = 0, narrow = 0, ahead = 0;
    if (int_abs(base - (MID_W - 19)) > 10) return 0;
    for (int y=100; y>=30; y-=2) {
        int w = (int)r_line_x[y] - l_line_x[y];
        if (int_abs(ring_outer(y,side) - base) > 6) return 0;
        /* The tail of a crossing only opens the bottom of the image. */
        if (w >= 55) { ++wide; narrow=0; if (y<=80) ahead=1; }
        else if (wide >= 5 && ahead && reliable_pair(y) && w <= 43 && ++narrow >= 4) return 1;
    }
    return 0;
}

static void ring_update(void)
{
    static int candidate, votes, opened;
    static int32 left0, right0;
    /* Calibration hypothesis for this chassis: 8000 counts/m, 156 mm track. */
    const int per_rad = 1248;
    if (!ring_side) {
        int side = road_type.banmaxian || road_type.Cross ? 0 :
                   ring_open(1) ? 1 : ring_open(-1) ? -1 : 0;
        votes = side && side == candidate ? votes+1 : 1;
        candidate = side;
        if (!side || votes < 2) { guard_bend(); return; }
        ring_side = side;
        opened = votes = 0;
        huandao_stage = 2;
        left0 = motor_l.total_encoder;
        right0 = motor_r.total_encoder;
    }
    int dl = motor_l.total_encoder - left0, dr = motor_r.total_encoder - right0;
    int turn = ring_side * (dl - dr), travel = (dl + dr)/2;
    if (travel > 12*8000 || turn < -per_rad || turn > 8*per_rad) {
        ring_side = 0;
        huandao_stage = 1;
        return;
    }
    if (huandao_stage == 2) {
        /* Reject a single noisy row. The border of the IPM can clip the opening. */
        int wide=0, normal=0;
        for (int y=90; y<=98; y+=2) {
            int w = (int)r_line_x[y] - l_line_x[y];
            wide += w >= 49;
            normal += reliable_pair(y) && w <= 42;
        }
        if (wide >= 3) opened=1;
        if (opened && normal >= 3) huandao_stage=3;
        else if (travel > 2*8000) { ring_side=0; huandao_stage=1; return; }
    }
    if (huandao_stage==3 && turn > per_rad) huandao_stage=4;
    if (huandao_stage==4 && turn > 42*per_rad/10) huandao_stage=5;
    if (huandao_stage==5 && turn > 57*per_rad/10 && exit_visible()) huandao_stage=6;
    if (huandao_stage==6 && reliable_pair(92) && reliable_pair(74) &&
        int_abs((int)m_line_x[92]-m_line_x[74]) <= 3) {
        ring_side=0; huandao_stage=1; return;
    }
    for (int y=MT9V03X_H-1; y>search_line_end; --y) {
        int mid;
        if (huandao_stage==2 || (huandao_stage==6 && outer_visible(y))) {
            if (!(ring_side>0 ? l_search_flag[y] : r_search_flag[y])) continue;
            mid = ring_side>0 ? l_line_x[y]+19 : r_line_x[y]-19;
        } else if (huandao_stage==3 || huandao_stage==5 || huandao_stage==6) {
            if (!(ring_side>0 ? r_search_flag[y] : l_search_flag[y])) continue;
            int lower = y+10 < MT9V03X_H ? y+10 : MT9V03X_H-1;
            int x = ring_side>0 ? r_line_x[y] : l_line_x[y];
            int other = ring_side>0 ? r_line_x[lower] : l_line_x[lower];
            int slope = LIMIT_AB(ring_side*(x-other),0,13);
            mid = x - ring_side*(19 + slope*slope/20);
        } else continue;
        m_line_x[y] = (uint8)LIMIT_AB(mid,1,MT9V03X_W-2);
    }
}
