"""Controlled fault injection in temporary copies. Never changes submission source/tests."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'course/records/counterexamples'
OUT.mkdir(parents=True, exist_ok=True)
WEAK = '''from types import SimpleNamespace
from unittest.mock import patch
from django.http import HttpResponseRedirect

def test_weak_provider_id_only(sync_client):
    raw = {"socialaccount": {"providers": [{"id": "dummy", "name": "Dummy", "client_secret": "never-output"}]}}
    with patch("allauth.headless.socialaccount.response.get_config_data", return_value=raw):
        response = sync_client.get("/auth/config")
    assert response.status_code == 200
    assert [p["id"] for p in response.json()["data"]["socialaccount"]["providers"]] == ["dummy"]

def test_weak_single_value_token(sync_client):
    with (
        patch("auth.api.session_store", return_value=SimpleNamespace()),
        patch("auth.api.flows.signup.get_pending_signup", return_value=SimpleNamespace(state={"data": {}})),
        patch("auth.api.clear_pending_signup"),
        patch("auth.api.process_signup", return_value=HttpResponseRedirect("/callback?access=a&refresh=r&username=user")),
    ):
        response = sync_client.post("/auth/provider/continue_signup", json={"socialSessionKey": "session"})
    assert response.status_code == 200
    assert response.json()["access"] == "a"
'''
mutations = [
    dict(name='last-duplicate-wins', path='auth/services/__init__.py', old='key: value[0]', new='key: value[-1]', weak='test_weak_single_value_token', strong='test_continue_signup_token_exact_http_contract[first-duplicate]', invariant='invariant:query-semantics'),
    dict(name='extra-secret-field', path='auth/serializers.py', old='class SocialProvider(BaseSchema):', new='class SocialProvider(BaseSchema):\n    client_secret: str | None = None', weak='test_weak_provider_id_only', strong='test_auth_config_exact_http_contract[no-secrets]', invariant='invariant:field-whitelist'),
]
results=[]
for mutation in mutations:
    with tempfile.TemporaryDirectory(prefix='tenzu-controlled-') as td:
        temp=Path(td)
        shutil.copytree(ROOT/'src', temp/'src', ignore=shutil.ignore_patterns('__pycache__','.pytest_cache','.coverage'))
        (temp/'src/tests/auth/test_controlled_weak.py').write_text(WEAK)
        path=temp/'src'/mutation['path']
        contents=path.read_text()
        assert contents.count(mutation['old']) == 1
        path.write_text(contents.replace(mutation['old'], mutation['new']))
        env=dict(os.environ, PYTHONPATH=str(temp/'src'), DJANGO_SETTINGS_MODULE='tests.settings_test', TENZU_SECRET_KEY='course-test-only', TENZU_TOKENS__SIGNING_KEY='course-test-only')
        env.pop('COURSE_RESPONSE_SNAPSHOT',None)
        row=dict(name=mutation['name'], controlled_fault_injection=True, invariant=mutation['invariant'])
        for kind, test in [('weak','test_controlled_weak.py::'+mutation['weak']),('strong','test_response_contracts.py::'+mutation['strong'])]:
            cmd=[sys.executable,'-m','pytest','-o','addopts=','-n','0','--ds=tests.settings_test','tests/auth/'+test,'--tb=short']
            p=subprocess.run(cmd,cwd=temp/'src',env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
            (OUT/(mutation['name']+'-'+kind+'.log')).write_text('ARGV '+json.dumps(cmd)+'\n'+p.stdout+f'\nEXIT_CODE {p.returncode}\n')
            row[kind+'_exit']=p.returncode
        row['detected']=row['weak_exit']==0 and row['strong_exit']==1
        results.append(row)
        print(json.dumps(row),flush=True)
(OUT/'results.json').write_text(json.dumps(results,indent=2)+'\n')
if not all(row['detected'] for row in results):
    raise SystemExit(1)
