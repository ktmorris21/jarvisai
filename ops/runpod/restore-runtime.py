"""Restore pinned upstream CUDA runtime, using verified persistent cache first."""
import hashlib
import pathlib
import shutil
import tarfile

CACHE = pathlib.Path('/workspace-global/runtime/b12977')
BASE = 'https://github.com/ggml-org/llama.cpp/releases/download/b12977/'
ARCHIVES = {
    'llama-b12977-bin-ubuntu-cuda-12.8-x64.tar.gz': '894a5a682bf6dd95782b2f3225da8eb042ec99dc1d934b0d6d8ac1088a2b9ef9',
    'cudart-llama-b12977-bin-ubuntu-cuda-12.8-x64.tar.gz': '55bdcd57443b431f9397a7256dc9d292ceb9b001e452405be0d72662bc948964',
}

def verify(path, expected):
    with path.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    if digest != expected:
        raise RuntimeError(f'Archive checksum mismatch: {path.name}')

def restore():
    marker = pathlib.Path('runtime.done')
    marker.unlink(missing_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    for name, expected in ARCHIVES.items():
        cached = CACHE / name
        local = pathlib.Path(name)
        if cached.exists():
            shutil.copyfile(cached, local)
            verify(local, expected)
            print(name, 'cached SHA256 OK', flush=True)
        else:
            import requests
            with requests.get(BASE+name, stream=True, timeout=(15,90)) as response:
                response.raise_for_status()
                with local.open('wb') as f:
                    for block in response.iter_content(1024*1024):
                        f.write(block)
            verify(local, expected)
            shutil.copyfile(local, cached)
            print(name, 'downloaded SHA256 OK', flush=True)
        with tarfile.open(local) as archive:
            archive.extractall('runtime', filter='data')
        print(name, 'extracted', flush=True)
    marker.touch()

if __name__ == '__main__':
    restore()
