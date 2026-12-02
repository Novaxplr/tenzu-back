"""Check the extraction AST, frozen tests/rules and allowed production paths."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[2]
BASE='7b64738e95ee4142b884acc1396a5a87bd381d6b'
def old(path):
    return subprocess.check_output(['git','show',BASE+':'+path],cwd=ROOT,text=True)
def func(text,name):
    return next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name==name)
api_path='src/auth/api/__init__.py'
service_path='src/auth/services/__init__.py'
before=func(old(api_path),'continue_signup_to_provider')
after=func((ROOT/api_path).read_text(),'continue_signup_to_provider')
helper=func((ROOT/service_path).read_text(),'serialize_social_signup_response')
assert ast.dump(ast.Module(body=before.body[:-3],type_ignores=[]))==ast.dump(ast.Module(body=after.body[:-1],type_ignores=[])), 'API side-effect prefix changed'
class RenameInput(ast.NodeTransformer):
    def visit_Attribute(self,node):
        if isinstance(node.value,ast.Name) and node.value.id=='response' and node.attr=='url':
            return ast.Name(id='redirect_url',ctx=ast.Load())
        return self.generic_visit(node)
expected=RenameInput().visit(ast.Module(body=before.body[-3:],type_ignores=[]))
actual=ast.Module(body=helper.body[1:],type_ignores=[])
assert ast.dump(expected)==ast.dump(actual), 'Extracted logic differs beyond input variable'
manifest=json.loads((ROOT/'course/records/baseline-manifest.json').read_text())
for path, sha in manifest['sha256'].items():
    assert hashlib.sha256((ROOT/path).read_bytes()).hexdigest()==sha, path+' changed after baseline'
changed=subprocess.check_output(['git','diff',BASE,'--name-only','--','src'],cwd=ROOT,text=True).splitlines()
assert set(changed)=={api_path,service_path},changed
result={'verdict':'pass','baseline_commit':BASE,'checks':['API side-effect prefix AST unchanged','Moved translation AST identical except response.url -> redirect_url','Baseline tests byte-for-byte unchanged','Protected invariant YAML byte-for-byte unchanged','Exactly two production files differ'],'reviewer':'Automated AST and hash checks executed by same Codex agent; no independent human approval claimed'}
print(json.dumps(result,indent=2))
