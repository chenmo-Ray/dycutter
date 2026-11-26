import sys, os, json
sys.path.insert(0, '.')
from workbench import feed_ref as F
def step(m, d=None):
    print('[step]', m, flush=True)
v = os.path.join('..', '_research', 'douyin_samples', '13_shuangge_daima_dapian',
                 '7690213760081972518.mp4')
r = F.run(video=v, mode='visual', name='双哥·代码大片',
          workdir='_feed/test13', onstep=step)
print('OK=', r.get('ok'), 'ERR=', r.get('error'), flush=True)
print(json.dumps(r.get('result', {}), ensure_ascii=False)[:1200], flush=True)
print('frames:', len(r.get('frames') or []), flush=True)
