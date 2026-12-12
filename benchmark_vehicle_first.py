"""Isolated HTTP dashboard benchmark. No Render or marketplace requests."""
import argparse
import http.client
import json
import os
import resource
import signal
import statistics
import subprocess
import sys
import threading
import time

def child(repeats):
    import app
    from http.server import ThreadingHTTPServer
    resource.setrlimit(resource.RLIMIT_AS,(512*1024**2,512*1024**2))
    settings=app.choose_city(app.STATE['settings'],'memphis')
    app.STATE['settings']=settings
    server=ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    wall=[];cpu=[];output=[]
    try:
        for i in range(repeats):
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=60)
            w=time.perf_counter();c=time.process_time()
            conn.request('GET','/api/state',headers={'Accept-Encoding':'gzip'})
            res=conn.getresponse(); data=res.read()
            wall.append(time.perf_counter()-w);cpu.append(time.process_time()-c)
            conn.close()
            if res.status!=200:raise RuntimeError(f'HTTP {res.status}')
            output.append(len(data))
    finally:server.shutdown();server.server_close()
    return {'cold_s':round(wall[0],4),'median_s':round(statistics.median(wall[1:] or wall),4),
            'samples_s':[round(x,4) for x in wall],'cpu_s':[round(x,4) for x in cpu],
            'gzip_bytes':output,'rss_mib':round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2),
            'cars':sum(v['yard'] in settings['selected_yards'] for v in app.STATE['vehicles'])}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--child',action='store_true')
    p.add_argument('--repo',default='.')
    p.add_argument('--repeats',type=int,default=6)
    a=p.parse_args()
    if a.child:
        sys.path.insert(0,os.getcwd())
        print(json.dumps(child(a.repeats)));return
    # Child is pinned to one CPU and runnable for half of each 100ms period.
    # This controls local scheduling/time, not Render hardware/network latency.
    script=os.path.abspath(__file__)
    env=os.environ.copy();env['PYTHONPATH']=os.path.abspath(a.repo)
    proc=subprocess.Popen(['taskset','-c',str(min(os.sched_getaffinity(0))),sys.executable,script,'--child','--repeats',str(a.repeats)],cwd=a.repo,env=env,stdout=subprocess.PIPE,text=True)
    while proc.poll() is None:
        time.sleep(.05)
        if proc.poll() is not None:break
        proc.send_signal(signal.SIGSTOP)
        time.sleep(.05)
        proc.send_signal(signal.SIGCONT)
    out,_=proc.communicate()
    if proc.returncode:raise SystemExit(proc.returncode)
    print(out.strip())

if __name__=='__main__':main()
