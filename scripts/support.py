import os, socket, subprocess, tempfile, time
from contextlib import contextmanager
from pathlib import Path
import httpx
ROOT=Path(__file__).resolve().parents[1]

@contextmanager
def server(base=None,**extra_env):
    if base:
        yield base.rstrip("/");return
    with tempfile.TemporaryDirectory(prefix="twiggy-") as tmp:
        with socket.socket() as s:
            s.bind(("127.0.0.1",0));port=s.getsockname()[1]
        url=f"http://127.0.0.1:{port}"
        env={**os.environ,"PORT":str(port),"PUBLIC_BASE_URL":url,"INTERNAL_MCP_URL":url+"/mcp","TWIGGY_DB":str(Path(tmp)/"eval.sqlite3"),**extra_env}
        log=Path(tmp)/"server.log"
        with log.open("w") as output:
            proc=subprocess.Popen([os.sys.executable,"-m","uvicorn","twiggy.main:app","--host","127.0.0.1","--port",str(port)],cwd=ROOT,env=env,stdout=output,stderr=subprocess.STDOUT)
            try:
                with httpx.Client(trust_env=False,timeout=1) as c:
                    for _ in range(100):
                        if proc.poll() is not None: raise RuntimeError(log.read_text())
                        try:
                            if c.get(url+"/api/health").status_code==200: break
                        except httpx.HTTPError: pass
                        time.sleep(.2)
                    else: raise RuntimeError("Server did not start: "+log.read_text())
                yield url
            finally:
                proc.terminate()
                try: proc.wait(timeout=5)
                except subprocess.TimeoutExpired: proc.kill();proc.wait()
                for line in log.read_text().splitlines():
                    if "Genie LLM fallback:" in line or "Genie LLM recovery:" in line:
                        print(line, flush=True)


def chat(client,base,token,text):
    start=time.perf_counter()
    response=client.post(base+"/api/chat",headers={"Authorization":"Bearer "+token},json={"message":text})
    response.raise_for_status()
    import json
    events=[json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    result=next((e for e in reversed(events) if e["type"]=="done"),None)
    if result is None: raise RuntimeError(str(events))
    result["wall_ms"]=round((time.perf_counter()-start)*1000,2)
    return result,events
