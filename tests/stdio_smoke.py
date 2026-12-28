"""Actual packaged SDK process/stdio integration test with an isolated mock transport."""
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading

# Child launches real packaged main through runpy. Every HTTP call is mocked and
# guarded by method+host checks. No real credentials, no dependency on API.
CHILD = r"""
import runpy, json
import dify_plugin
import requests
from unittest.mock import MagicMock
from socket import socket
# Deny socket connects independently of requests to prevent accidental network.
def deny(*a, **k):
    raise RuntimeError("network disabled in test subprocess")
socket.connect = deny
socket.connect_ex = deny
def mocked(self, method, url, **kwargs):
    assert kwargs.get('allow_redirects') is False
    auth=kwargs.get('headers',{}).get('Authorization')
    assert auth in ('Bearer stdio-test-key','Bearer stdio-bad-key')
    out=MagicMock()
    out.__enter__.return_value=out
    out.__exit__.return_value=False
    if method.upper()=='GET':
        assert url=='https://api.easyroute.space/v1/models'
        out.status_code=401 if auth.endswith('bad-key') else 200
        out.json.return_value={'data':[{'id':'deepseek-v4.1-flash'}]}
        return out
    assert method.upper()=='POST' and url=='https://api.easyroute.space/v1/chat/completions'
    body=kwargs['json']
    assert 'user' not in body and body['easyroute']=={'timeout_ms':90000}
    mode=body['model']
    out.status_code=200
    if kwargs.get('stream'):
        assert body['stream_options']=={'include_usage':True}
        chunks=[
            {'model':mode,'choices':[{'delta':{'content':'mock '},'finish_reason':None}]},
            {'model':mode,'choices':[{'delta':{'content':'answer'},'finish_reason':'stop'}]},
            {'model':mode,'choices':[],'usage':{'prompt_tokens':6,'completion_tokens':2}}
        ]
        out.iter_lines.return_value=['data: '+json.dumps(x) for x in chunks]+['data: [DONE]']
    else:
        out.json.return_value={'model':mode,'choices':[{'message':{'content':'mock answer'}}],
                              'usage':{'prompt_tokens':6,'completion_tokens':2}}
    return out
requests.Session.request=mocked
runpy.run_module("main",run_name="__main__")
"""

def main():
    root=Path(sys.argv[1]).resolve()
    env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1","INSTALL_METHOD":"local","PYTHONUNBUFFERED":"1"}
    env.pop("REMOTE_INSTALL_KEY",None);env.pop("REMOTE_INSTALL_URL",None)
    proc=subprocess.Popen([sys.executable,"-c",CHILD],cwd=root,env=env,
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                          text=True,bufsize=1)
    pipe=queue.Queue()
    def getlines():
        for line in proc.stdout:
            if line.strip():
                try: pipe.put(json.loads(line))
                except json.JSONDecodeError: continue
    threading.Thread(target=getlines,daemon=True).start()
    try:
        boot=pipe.get(timeout=15)
        assert boot["name"]=="easyroute" and boot["icon"]=="icon.png"
        def call(sid,data):
            req={"session_id":sid,"event":"request","data":{"type":"model","provider":"easyroute","user_id":"synthetic-test-user",**data}}
            proc.stdin.write(json.dumps(req)+"\n");proc.stdin.flush()
            frames=[]
            while True:
                obj=pipe.get(timeout=12)
                if obj.get("session_id")!=sid: continue
                message=obj["data"]; frames.append(message)
                if message.get("type")=="end":return frames
        v=call("valid",{"action":"validate_provider_credentials","credentials":{"api_key":"stdio-test-key"}})
        assert any(x.get("type")=="stream" and x.get("data",{}).get("result") is True for x in v),v
        print("PASS real plugin main stdio credential validation (synthetic mock)")
        bad=call("invalid",{"action":"validate_provider_credentials","credentials":{"api_key":"stdio-bad-key"}})
        assert any(x.get("type")=="error" for x in bad),bad
        assert 'stdio-bad-key' not in json.dumps(bad)
        print("PASS invalid credential rejected; no key in error response")
        core={"action":"invoke_llm","model_type":"llm","model":"deepseek-v4.1-flash",
              "credentials":{"api_key":"stdio-test-key"},"model_parameters":{"max_tokens":20},
              "prompt_messages":[{"role":"user","content":"Synthetic test"}],"stop":None,"tools":None}
        for stream in (False,True):
            results=call("stream" if stream else "complete",{**core,"stream":stream})
            assert not any(x.get("type")=="error" for x in results),results
            payload=[x["data"] for x in results if x.get("type")=="stream"]
            assert payload and "mock " in json.dumps(payload),payload
            total=json.dumps(payload)
            assert "stdio-test-key" not in total and "synthetic-test-user" not in total
            assert '"total_tokens": 8' in total,total
            print(f"PASS actual plugin stdio invoke_llm stream={stream}, token total=8, sanitized output")
        print("PASS four actual SDK wire-level exchanges from package main; no real network.")
    finally:
        proc.terminate()
        try:proc.wait(timeout=4)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()
if __name__=="__main__":main()
