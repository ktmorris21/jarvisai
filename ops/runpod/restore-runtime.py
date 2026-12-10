import requests, pathlib, hashlib, tarfile, shutil
d=pathlib.Path('/workspace-global/runtime/b12977')
names=['llama-b12977-bin-ubuntu-cuda-12.8-x64.tar.gz','cudart-llama-b12977-bin-ubuntu-cuda-12.8-x64.tar.gz']
j=requests.get('https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/b12977',timeout=15).json()
assert j['target_commitish']=='1579b02545274244eb159d204218d8dfab37baf0'
for name in names:
 a=next(a for a in j['assets'] if a['name']==name)
 expected=a['digest'].split(':')[1]
 local=pathlib.Path(name)
 h=hashlib.sha256()
 with requests.get(a['browser_download_url'],stream=True,timeout=(15,90)) as r:
  r.raise_for_status()
  with local.open('wb') as f:
   for block in r.iter_content(1024*1024): f.write(block);h.update(block)
 assert h.hexdigest()==expected, name
 print(name,local.stat().st_size,'SHA256 OK',flush=True)
 shutil.copyfile(local,d/name)
 with tarfile.open(local) as tf: tf.extractall('runtime',filter='data')
 print(name,'extracted',flush=True)
pathlib.Path('runtime.done').touch()
