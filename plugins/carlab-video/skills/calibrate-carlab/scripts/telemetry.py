"""Triage a single run. Optional effective wheel-response identification, in native units."""
import argparse
import csv
import hashlib
import io
import json
import math
import re
import sys
from pathlib import Path

import numpy as np

TIME = {'t_ms':1., 't_us':.001, 't_s':1000.}
CORE = ('pwm_l','pwm_r','enc_l','enc_r')
ALIASES = {
    't_ms':'time_ms timestamp_ms 时间戳ms 时间ms',
    't_us':'time_us timestamp_us 时间戳us 时间us',
    't_s':'time_s timestamp_s 时间戳s 时间s',
    'pwm_l':'left_pwm pwm_left motor_l.duty 左pwm 左轮pwm',
    'pwm_r':'right_pwm pwm_right motor_r.duty 右pwm 右轮pwm',
    'enc_l':'encoder_l_raw motor_l.encoder_raw 左轮脉冲增量 左编码器增量',
    'enc_r':'encoder_r_raw motor_r.encoder_raw 右轮脉冲增量 右编码器增量',
    'gyro_z_dps':'yaw_dps gyro_z_deg_s 角速度deg/s',
    'battery_v':'vbat_v 电池电压v',
    'capture_ms':'frame_capture_ms', 'apply_ms':'frame_apply_ms',
    'frame_id':'frame_no 帧号', 'speed_mps':'ground_speed_mps',
    'target_l':'motor_l.target_speed', 'target_r':'motor_r.target_speed',
    'angle_rad':'vision_rad', 'gyro_z_raw':'imu660rb_gyro_z',
}


def norm(name):
    return re.sub(r'[\s_()（）\[\].-]', '', str(name)).lower()


def rows(path):
    if path.suffix.lower()=='.xlsx':
        import openpyxl
        book = openpyxl.load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            if len(book.worksheets)!=1:
                raise ValueError('请先将每次试跑单独导出，不能自动合并工作表')
            yield from book.worksheets[0].values
        finally:
            book.close()
    else:
        raw = path.read_bytes()
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = raw.decode('gb18030')
        head = next((s for s in text.splitlines() if s.strip()),'')
        sep = max(',\t;',key=head.count)
        if head.count(sep):
            yield from csv.reader(io.StringIO(text), delimiter=sep)
        else:
            for line in text.splitlines():
                yield line.split()


def number(v):
    try:
        f = float(v)
        if math.isfinite(f):
            return f
    except (ValueError,TypeError):
        pass
    return np.nan


def load(path, mapping):
    it = (r for r in rows(path) if any(v is not None and str(v).strip() for v in r))
    header = [str(x).strip() for x in next(it, [])]
    if not header or all(math.isfinite(number(x)) for x in header):
        raise ValueError('表头缺失，请先核对各列含义和单位')
    aliases = {norm(v):k for k,values in ALIASES.items() for v in [k,*values.split()]}
    for k, v in mapping.items():
        if k not in ALIASES or v not in header:
            raise ValueError(f'列映射无效 {k}={v}')
        aliases[norm(v)] = k
    cols = {}
    for i,name in enumerate(header):
        k = aliases.get(norm(name))
        if k is not None:
            if k in cols:
                raise ValueError('列含义重复 '+k)
            cols[k] = i
    times = TIME.keys() & cols.keys()
    if len(times)!=1:
        raise ValueError('需要一个明确单位的时间列 t_ms / t_us / t_s，当前表头 '+str(header[:14]))
    data = []
    for i,row in enumerate(it,2):
        if len(row)!=len(header):
            raise ValueError(f'第 {i} 条记录列数不一致')
        data.append([number(row[j]) for j in cols.values()])
    if len(data)<2:
        raise ValueError('至少需要两条记录')
    a = dict(zip(cols,np.array(data).T))
    unit = times.pop()
    t = a.pop(unit)*TIME[unit]
    if not np.isfinite(t).all():
        raise ValueError('存在空白或无效时间戳，需核对原始日志')
    a['t_ms'] = t
    return a, [s for i,s in enumerate(header) if i not in cols.values()]


def inspect(a, tick):
    t = a['t_ms']
    dt = np.diff(t)
    missing = [k for k in CORE if k not in a]
    invalid = {k:int(np.isnan(v).sum()) for k,v in a.items() if np.isnan(v).any()}
    result = dict(rows=len(t), duration_ms=round(float(t[-1]-t[0]),4),
                  median_ms=round(float(np.median(dt)),4), nominal_ms=tick,
                  duplicate=int((dt==0).sum()), backwards=int((dt<0).sum()),
                  gaps=int((dt>1.5*tick).sum()), irregular=int((abs(dt-tick)>.1*tick).sum()),
                  missing=missing, invalid=invalid, fields=list(a))
    if {'capture_ms','apply_ms','frame_id'} <= a.keys():
        ids = a['frame_id']
        changes = np.r_[True, ids[1:]!=ids[:-1]]
        lags = (a['apply_ms'] - a['capture_ms'])[changes & np.isfinite(ids)]
        lags = lags[np.isfinite(lags)]
        result['invalid_lags'] = int((lags<0).sum())
        if len(lags) and lags.min()>=0:
            result['latency_ms_p50_p95'] = np.percentile(lags,[50,95]).round(3).tolist()
    reasons = []
    if missing or any(k in invalid for k in CORE):
        reasons.append('缺少完整的双轮有符号 PWM 或原始增量')
    if result['irregular']:
        reasons.append('采样不连续或周期不符')
    if len(t)<200:
        reasons.append('有效数据不足 200 行')
    if not reasons:
        for side in 'lr':
            u,y = a['pwm_'+side],a['enc_'+side]
            if np.any(np.abs(y-np.rint(y))>1e-6):
                reasons.append(side+' 编码器非整数，核对是否为滤波值')
            if np.ptp(u)==0 or np.ptp(y)==0:
                reasons.append(side+' 缺少输入或输出变化')
            if np.max(np.abs(u))>8000:
                reasons.append(side+' PWM 超出当前固件范围')
    result['blocked'] = reasons
    return result


def fingerprint(a):
    # Exclude names, absolute timestamps and optional channels to detect re-exports.
    return hashlib.sha256(np.stack([a[k] for k in CORE]).astype('<f8').tobytes()).hexdigest()


def rollout(u, y0, p):
    # PWM[k] starts after reading enc[k]. Warm-up is excluded from scoring.
    d = p['extra_ticks']
    out = np.empty(len(u))
    out[:d+1] = y0
    a,b = p['a'],p['b']
    for i in range(d+1,len(u)):
        out[i] = a*out[i-1] + b*u[i-1-d]
    return out


def scores(y, predicted):
    error = predicted[20:]-y[20:]
    return dict(rmse_ticks=round(float(np.mean(error**2)**.5),4),
                p95_abs_ticks=round(float(np.percentile(abs(error),95)),4))


def identify(u,y,tick):
    # Empirical model of the recorded PWM -> pulses path, not the body dynamics.
    candidates = []
    for d in range(7):
        X = np.column_stack([y[6:-1],u[6-d:len(u)-1-d]])
        (a,b),_,rank,_ = np.linalg.lstsq(X,y[7:],rcond=None)
        if rank<2 or not (0<a<1 and b>0):
            continue
        p = dict(a=float(a),b=float(b),extra_ticks=d,
                 tau_ms=round(-tick/math.log(a),3), extra_ms=d*tick)
        pred = rollout(u,y[0],p)
        candidates.append((float(np.mean((pred[20:]-y[20:])**2)),p))
    if not candidates:
        raise ValueError('未得到稳定的正增益模型，需核对方向、单位和激励')
    candidates.sort(key=lambda pair:pair[0])
    err,p = candidates[0]
    if err>=np.var(y[20:]):
        raise ValueError('拟合误差过大，不能使用该段估计响应')
    p['check_delay'] = p['extra_ticks']==6 or (len(candidates)>1 and candidates[1][0]<=1.05*err)
    return p


def analyse(path, tick=5., mapping=None, fit=None, validate=None):
    if not math.isfinite(tick) or tick<=0:
        raise ValueError('采样周期须为正数')
    a,unknown = load(path,mapping or {})
    info = inspect(a,tick)
    info['unmapped'] = unknown[:12]
    if fit is None and validate is None:
        return info
    if info['blocked']:
        raise ValueError(' / '.join(info['blocked']))
    signature = fingerprint(a)
    if validate is not None:
        model = json.loads(validate.read_text('utf-8-sig'))
        if model.get('schema')!='wheel-increments-v1' or model['tick_ms']!=tick:
            raise ValueError('模型格式或控制周期不一致')
        if model['source']==signature:
            raise ValueError('与标定数据重复，需另一次独立试跑')
        info['role']='验证'
    else:
        model = dict(schema='wheel-increments-v1', tick_ms=tick, source=signature, wheels={})
        info['role']='标定'
    for side in 'lr':
        u,y = a['pwm_'+side],a['enc_'+side]
        if validate is None:
            model['wheels'][side] = identify(u,y,tick)
        p = model['wheels'][side]
        info[side] = dict(tau_ms=p['tau_ms'],extra_ms=p['extra_ms'],check_delay=p['check_delay'],
                          **scores(y,rollout(u,y[0],p)))
    if fit is not None:
        with fit.open('x',encoding='utf8') as f:
            json.dump(model,f,indent=2,allow_nan=False)
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('log',type=Path)
    parser.add_argument('--tick-ms',type=float,default=5.)
    parser.add_argument('--map',action='append',default=[],metavar='t_ms=时间戳')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--fit',type=Path,metavar='NEW_MODEL')
    mode.add_argument('--validate',type=Path,metavar='FROZEN_MODEL')
    args = parser.parse_args()
    try:
        result = analyse(args.log,args.tick_ms,dict(s.split('=',1) for s in args.map),
                         args.fit,args.validate)
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
    except (OSError,ValueError,KeyError,ImportError) as e:
        print('处理失败',str(e)[:300],file=sys.stderr)
        sys.exit(1)


if __name__=='__main__':
    main()
