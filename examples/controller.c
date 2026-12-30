// Minimal example for --plugin. No map or ground truth available.
#include "controller.h"
void control(const Input *in, Output *out) {
    static float error;
    if (in->fresh) {
        int sum=0, n=0;
        for(int i=0;i<188;i++) {
            if(in->raw[56][i]>130) { sum+=i; n++; }
        }
        if(!n) { out->stop=1; return; }
        error=(sum/(float)n-94)/94.0f;
    }
    float v=in->target_m_s*in->ticks_per_m*in->dt;
    out->left_pwm=v*22*(1+error)+12*(v-in->left_ticks);
    out->right_pwm=v*22*(1-error)+12*(v-in->right_ticks);
    out->angle_rad=error;
}
