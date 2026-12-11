"""Fetch everything milestones 2 and 3 need into a folder outside the repo (Addendum E1).

    python tools\\fetch_downloads.py --list     show the download list (no network)
    python tools\\fetch_downloads.py --check    ask each server whether its files are there (downloads nothing)
    python tools\\fetch_downloads.py            download; safe to run again, it resumes where it stopped

Standard library only. Every file with a published checksum is verified against it.
One file (Lumbra's Gigabase) has a consent step and an automation check on its site, so the
script opens the page and you click that download yourself.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
import zipfile
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
USER_AGENT = "pgn-fetch/1.0"          # deliberately generic: no names, no project details
CHECKED_ON = "1 December 2026"        # when the sources, sizes and terms below were looked up


@dataclass(frozen=True)
class Item:
    group: str
    path: str                  # relative to the download folder
    url: str
    size: int | None = None    # exact bytes; None for files their publisher keeps updating
    sha256: str | None = None
    check: str = ""            # "zip" or "authenticode", besides size and checksum


# --------------------------------------------------------------------------- what to fetch

# Python packages, pinned with the checksums their index publishes: (folder, file, url, bytes, sha256).
PACKAGES: list[tuple[str, str, str, int, str]] = [
    ("py312", "backports_zstd-1.8.1-cp312-cp312-win_amd64.whl",
     "https://files.pythonhosted.org/packages/a9/23/94b74154213f51b69813f78a6df880605d10b23fa1e02448fd766fd151bc/backports_zstd-1.8.1-cp312-cp312-win_amd64.whl",
     319_522, "4fac8f6d329ac57ca68e6de48fd24cacdef19147da33463dab338a4f5da860a6"),
    ("py312", "beautifulsoup4-4.15.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/88/c6/92fcd42f1ba33e1184263f25bfabf3d27c383410470f169e4b8163bf9c17/beautifulsoup4-4.15.0-py3-none-any.whl",
     109_924, "d6f88de62e1d4e38ecb1077eb9724cd0eff29d2a08ca16a401e9b9e93f117cf9"),
    ("py312", "certifi-2026.11.20-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/6d/39/5eec3296860b94ac20bb8ed807725b88f6adfab3f343df592afd975f5f86/certifi-2026.11.20-py3-none-any.whl",
     127_913, "7422df25243767b9877031a2248cb14d09ddac9beee846f4cef3d5c9191d488f"),
    ("py312", "charset_normalizer-3.5.3-cp312-cp312-win_amd64.whl",
     "https://files.pythonhosted.org/packages/82/78/7913aa5816c1606298274f47caf208efdd4245a0da1e309a13e518cc007b/charset_normalizer-3.5.3-cp312-cp312-win_amd64.whl",
     214_472, "40b2ba91f0851aa864994b3c7022e4d96d09026717e6a72e44410d6fb3a74a13"),
    ("py312", "chess-1.10.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/d6/d8/15cfcb738d2518daf04d34b23419bd359cbd8e09da50778ebac521774fc8/chess-1.10.0-py3-none-any.whl",
     154_405, "48ff7c084a370811819cfc753c2ee159942356ada70824666bd01ee3fca170d0"),
    ("py312", "colorama-0.4.6-py2.py3-none-any.whl",
     "https://files.pythonhosted.org/packages/d1/d6/3965ed04c63042e047cb6a3e6ed1a63a35087b6a609aa3a15ed8ac56c221/colorama-0.4.6-py2.py3-none-any.whl",
     25_335, "4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6"),
    ("py312", "einops-0.8.2-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/2a/09/f8d8f8f31e4483c10a906437b4ce31bdf3d6d417b73fe33f1a8b59e34228/einops-0.8.2-py3-none-any.whl",
     65_638, "54058201ac7087911181bfec4af6091bb59380360f069276601256a76af08193"),
    ("py312", "filelock-4.2.4-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/e0/1b/5e74289a1878e666bb4b65fe5805a04cafcac2aa5f519ef1ead67ef91c56/filelock-4.2.4-py3-none-any.whl",
     162_475, "301241438c57936ef93f4243a94f2559022268bfcf9b375a9a72eb0f8db8358e"),
    ("py312", "filelock-4.3.2-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/d7/4f/6429bb372197194e65bb33885cd112c7008c2b9cf7496285874aa274e506/filelock-4.3.2-py3-none-any.whl",
     244_905, "02a8801bc6b2a80921bf3d7895c63084d53bae2a3c86783adce5ae2b89a1825b"),
    ("py312", "fsspec-2026.9.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/6c/c0/a98505f18594f1bce828bb159cec0fcf9860562f1a2c85913409fc8f3d9e/fsspec-2026.9.0-py3-none-any.whl",
     221_738, "8dd6e646e99ea382bd85f97a45e6b526a442d79423a7dc673f1e2756d05fcb5f"),
    ("py312", "gdown-5.2.2-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/20/ad/0e30d078a2cc84a17a81c0a1f226d617edf12ddd375dafe021fb66a2c8b0/gdown-5.2.2-py3-none-any.whl",
     18_630, "e1ed2638abb931668725c79298900629b31e20f02b7c55a2685e9249edb51e09"),
    ("py312", "idna-3.20-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/58/a2/bb081bab032533a855d44de1d56f8e8426114ff1ba5d1f07a438a0a654f8/idna-3.20-py3-none-any.whl",
     69_583, "ab7ae7122974553370f0bdb919e1a960b2cd1bc1ef0276416d896db81c14582c"),
    ("py312", "jinja2-3.1.6-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/62/a1/3d680cbfd5f4b8f15abc1d571870c5fc3e594bb582bc3b64ea099db13e56/jinja2-3.1.6-py3-none-any.whl",
     134_899, "85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67"),
    ("py312", "maia2-0.11.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/9c/21/6ff621782cde9a98878d87e2a989a875f5a93f5abf207ccb8fc5acde3224/maia2-0.11.0-py3-none-any.whl",
     38_684, "939e69587026be62cd003b8cd1e6e2e66f1120390f68b9d363ce3da099c85029"),
    ("py312", "markupsafe-3.0.3-cp312-cp312-win_amd64.whl",
     "https://files.pythonhosted.org/packages/aa/5b/bec5aa9bbbb2c946ca2733ef9c4ca91c91b6a24580193e891b5f7dbe8e1e/markupsafe-3.0.3-cp312-cp312-win_amd64.whl",
     15_105, "26a5784ded40c9e318cfc2bdb30fe164bdb8665ded9cd64d500a34fb42067b1c"),
    ("py312", "mpmath-1.3.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/43/e3/7d92a15f894aa0c9c4b49b8ee9ac9850d6e63b03c9c32c0367a13ae62209/mpmath-1.3.0-py3-none-any.whl",
     536_198, "a0b2b9fe80bbcd81a6647ff13108738cfb482d481d826cc0e02f5b35e5c88d2c"),
    ("py312", "networkx-3.7-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/7e/cd/fe58041e9011f307c490e3e17dd48cc516448f7c698a3f2d9d9d65d7e6a8/networkx-3.7-py3-none-any.whl",
     2_142_205, "e3fd2c13a7814cee3746340d8d7f8598a67f16a58bf47fb7f8793fab6efca1b0"),
    ("py312", "numpy-2.5.5-cp312-cp312-win_amd64.whl",
     "https://files.pythonhosted.org/packages/d1/71/b1ce51834c21020d189332979d38ba7350eb6cd7ca8c8ec424a663b0ca6f/numpy-2.5.5-cp312-cp312-win_amd64.whl",
     12_580_189, "919eb420662b0b4ba34889df503f3d5329775b0c1d5f7e5f5af4fba8315b1e30"),
    ("py312", "pandas-2.3.3-cp312-cp312-win_amd64.whl",
     "https://files.pythonhosted.org/packages/86/41/585a168330ff063014880a80d744219dbf1dd7a1c706e75ab3425a987384/pandas-2.3.3-cp312-cp312-win_amd64.whl",
     10_992_722, "a16dcec078a01eeef8ee61bf64074b4e524a2a3f4b3be9326420cabe59c4778b"),
    ("py312", "PySocks-1.7.1-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/8d/59/b4572118e098ac8e46e399a1dd0f2d85403ce8bbaad9ec79373ed6badaf9/PySocks-1.7.1-py3-none-any.whl",
     16_725, "2725bd0a9925919b9b51739eea5f9e2bae91e83288108a9ad338b2e3a4435ee5"),
    ("py312", "python_dateutil-4.0.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/2f/a9/52b89563d154433d79b51ed1eb4842bf7334cb2696891a7fe135618853d7/python_dateutil-4.0.0-py3-none-any.whl",
     92_853, "a5e246f79eb80475e691bf93862cead98decd8a498cf53ba0516fcdc0f50dc1c"),
    ("py312", "pytz-2026.6-py2.py3-none-any.whl",
     "https://files.pythonhosted.org/packages/b6/25/564f3fc5b70c1398d706c51f2b1470d0ea0b1b2f96fee67877b6f5bdf3b6/pytz-2026.6-py2.py3-none-any.whl",
     506_321, "7fed3fee8fd6bd4a2b7b75a8d56021d0624127bf69bd5691f115db929ac570b3"),
    ("py312", "pyyaml-6.0.4-cp312-cp312-win_amd64.whl",
     "https://files.pythonhosted.org/packages/a3/95/307a6ceafbad9a08300743d19329c31726224e583e05c4fe5358522ba283/pyyaml-6.0.4-cp312-cp312-win_amd64.whl",
     154_452, "131d11bd9b60d705a6388366d77ed67850995a4d2be85fe149785a257c17e531"),
    ("py312", "pyzstd-0.19.1-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/4d/62/f55d1363512d1b1cc122af6ca5951008e42605b63675c7d6781affc7c475/pyzstd-0.19.1-py3-none-any.whl",
     23_779, "267e2eb0de0291dfcb7ccfebc4ffe75b2f9d84e7007ac38844f6ccafc6dce081"),
    ("py312", "requests-2.34.2-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/a0/f4/c67b0b3f1b9245e8d266f0f112c500d50e5b4e83cb6f3b71b6528104182a/requests-2.34.2-py3-none-any.whl",
     73_075, "2a0d60c172f83ac6ab31e4554906c0f3b3588d37b5cb939b1c061f4907e278e0"),
    ("py312", "setuptools-78.1.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/54/21/f43f0a1fa8b06b32812e0975981f4677d28e0f3271601dc88ac5a5b83220/setuptools-78.1.0-py3-none-any.whl",
     1_256_108, "3e386e96793c8702ae83d17b853fb93d3e09ef82ec62722e61da5cd22376dcd8"),
    ("py312", "soupsieve-4.1.3-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/f6/f7/be207468cac6ad79389f36cf1fce4f2836960df91659979ec486c727bb2e/soupsieve-4.1.3-py3-none-any.whl",
     59_792, "7a390d1a57d1ab7bb228531e9b8a750a5ebf87db774e0ef6faeeac057d22a5bf"),
    ("py312", "sympy-1.14.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/a2/09/77d55d46fd61b4a135c444fc97158ef34a095e5681d0a6c10b75bf356191/sympy-1.14.0-py3-none-any.whl",
     6_299_353, "e091cc3e99d2141a0ba2847328f5479b05d94a6635cb96148ccb3f34671bd8f5"),
    ("py312", "torch-2.8.0+cpu-cp312-cp312-win_amd64.whl",
     "https://download-r2.pytorch.org/whl/cpu/torch-2.8.0%2Bcpu-cp312-cp312-win_amd64.whl",
     619_352_539, "2be20b2c05a0cce10430cc25f32b689259640d273232b2de357c35729132256d"),
    ("py312", "tqdm-4.70.1-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/a7/03/921a3d3c75785aca9ebfbfcabfbc3a1be12e2ab5265deb026d55a5a3f83e/tqdm-4.70.1-py3-none-any.whl",
     80_199, "c293e525e6fef9c20e8728fd4612df02a0aa31bb5fe91ecd93e123b1b7bffa73"),
    ("py312", "typing_extensions-4.16.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/49/d3/b8441a820a491ddfc024b0b0cf0393375b75ea13866d9c66727e54c2fc80/typing_extensions-4.16.0-py3-none-any.whl",
     45_571, "481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8"),
    ("py312", "tzdata-2026.6-py2.py3-none-any.whl",
     "https://files.pythonhosted.org/packages/0a/66/9a06c2227fedfd4919f0eaaa8b94377d9730882a7e4f95823c9a331ab5e1/tzdata-2026.6-py2.py3-none-any.whl",
     348_210, "0a10eec6e13ef16b627fabed9a5f2ba61a62b1c67f327305f4e7e412a70b4aec"),
    ("py312", "urllib3-2.8.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/92/9d/c4e665119135114480843e7ab388fa94d8480650450e6f8e26b70d323a4c/urllib3-2.8.0-py3-none-any.whl",
     135_717, "0cf3cae568d36aa9576b28dfb35f11328f1cb974ca7647d9475ebb86c75ac6e3"),
    ("py313", "anyio-4.16.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/a9/16/7757fb84c819accc7d7e9af5291b261e4abb8627ee040f99e7d35ef2457a/anyio-4.16.0-py3-none-any.whl",
     134_521, "c66ae634e0b8228396b801741beb3294326d4b6102f7bba4041c0dfb58c29026"),
    ("py313", "backports_zstd-1.8.1-cp313-cp313-win_amd64.whl",
     "https://files.pythonhosted.org/packages/91/83/cb02455f792b9c080a21f1c3260b28ee94a080dc38da0046ab16072c6cb6/backports_zstd-1.8.1-cp313-cp313-win_amd64.whl",
     319_161, "5722220abdba4cb308d1c0f1092d74a3ab817feacca7f03c301d4599a67fbb69"),
    ("py313", "brotli-1.2.1-cp313-cp313-win_amd64.whl",
     "https://files.pythonhosted.org/packages/96/c2/0c7abb25013043d4bcf7dd768d343bf7dee6ce99ac8c172f7ee4aef1c772/brotli-1.2.1-cp313-cp313-win_amd64.whl",
     371_072, "e6c4fa55eab6b5684b33239597876a18a35ce1280b63ab960164032afbb8783f"),
    ("py313", "chess-1.10.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/d6/d8/15cfcb738d2518daf04d34b23419bd359cbd8e09da50778ebac521774fc8/chess-1.10.0-py3-none-any.whl",
     154_405, "48ff7c084a370811819cfc753c2ee159942356ada70824666bd01ee3fca170d0"),
    ("py313", "chess-1.11.2.tar.gz",
     "https://files.pythonhosted.org/packages/93/09/7d04d7581ae3bb8b598017941781bceb7959dd1b13e3ebf7b6a2cd843bc9/chess-1.11.2.tar.gz",
     6_131_385, "a8b43e5678fdb3000695bdaa573117ad683761e5ca38e591c4826eba6d25bb39"),
    ("py313", "click-8.5.1-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/31/7d/164b7ffc8624fe9efb4221bf9af485d5c1e41b9ae118045d2b6dc5457d8b/click-8.5.1-py3-none-any.whl",
     126_163, "8bb5376d2006950386f8c6427613334a2acadc5f559cb80e638d00b4df957e37"),
    ("py313", "colorama-0.4.6-py2.py3-none-any.whl",
     "https://files.pythonhosted.org/packages/d1/d6/3965ed04c63042e047cb6a3e6ed1a63a35087b6a609aa3a15ed8ac56c221/colorama-0.4.6-py2.py3-none-any.whl",
     25_335, "4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6"),
    ("py313", "filelock-4.2.4-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/e0/1b/5e74289a1878e666bb4b65fe5805a04cafcac2aa5f519ef1ead67ef91c56/filelock-4.2.4-py3-none-any.whl",
     162_475, "301241438c57936ef93f4243a94f2559022268bfcf9b375a9a72eb0f8db8358e"),
    ("py313", "filelock-4.3.2-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/d7/4f/6429bb372197194e65bb33885cd112c7008c2b9cf7496285874aa274e506/filelock-4.3.2-py3-none-any.whl",
     244_905, "02a8801bc6b2a80921bf3d7895c63084d53bae2a3c86783adce5ae2b89a1825b"),
    ("py313", "fsspec-2026.9.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/6c/c0/a98505f18594f1bce828bb159cec0fcf9860562f1a2c85913409fc8f3d9e/fsspec-2026.9.0-py3-none-any.whl",
     221_738, "8dd6e646e99ea382bd85f97a45e6b526a442d79423a7dc673f1e2756d05fcb5f"),
    ("py313", "h11-0.16.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/04/4b/29cac41a4d98d144bf5f6d33995617b185d14b22401f75ca86f384e87ff1/h11-0.16.0-py3-none-any.whl",
     37_515, "63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86"),
    ("py313", "hf_xet-1.8.0-cp38-abi3-win_amd64.whl",
     "https://files.pythonhosted.org/packages/97/4d/2c76a992b370ff77d0b5219275779f8c9a7dabb8ee649deb265dfed84d0f/hf_xet-1.8.0-cp38-abi3-win_amd64.whl",
     3_911_559, "92188598dedc1e1f5609bd718d4db8687a6c89915553912571e2f587892eecec"),
    ("py313", "httpcore2-2.17.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/ec/0b/617a09b1d9c80717d1ab0c48184504504fa39ec784ee070b0f4aa2107f0a/httpcore2-2.17.0-py3-none-any.whl",
     86_100, "72e3674317e5d6bdfc4ca5ea52e4b05302b0b185f95eecfb7dd9399230c51a6f"),
    ("py313", "httpx2-2.17.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/a6/3c/6112b7c372a84a332db85f208ba31fccf9287d6ca67d6107c454e00ba4f3/httpx2-2.17.0-py3-none-any.whl",
     100_259, "4345a932391496a082b65929f72260dbc9ce5cd2d21bcb28d00f0569935a6eb1"),
    ("py313", "huggingface_hub-2.5.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/2f/fa/918231dbefebfee731685a29f7677c7105bf59901532c416aa333a91959f/huggingface_hub-2.5.0-py3-none-any.whl",
     863_578, "f8565260f2031f5a62301d01d8d80bf6f889390f3c3f1b1cfe6d7e10b5a02db8"),
    ("py313", "idna-3.20-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/58/a2/bb081bab032533a855d44de1d56f8e8426114ff1ba5d1f07a438a0a654f8/idna-3.20-py3-none-any.whl",
     69_583, "ab7ae7122974553370f0bdb919e1a960b2cd1bc1ef0276416d896db81c14582c"),
    ("py313", "inflate64-1.0.4-cp313-cp313-win_amd64.whl",
     "https://files.pythonhosted.org/packages/e7/4f/5784ee1eb8260f2310e24ef2883f1f494f9332bcfde4ed14ee780372149e/inflate64-1.0.4-cp313-cp313-win_amd64.whl",
     35_578, "3983f53b590ff7d0ba243f664ce852aca882482f30f7a8eab33e10d769336d0c"),
    ("py313", "jinja2-3.1.6-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/62/a1/3d680cbfd5f4b8f15abc1d571870c5fc3e594bb582bc3b64ea099db13e56/jinja2-3.1.6-py3-none-any.whl",
     134_899, "85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67"),
    ("py313", "markupsafe-3.0.3-cp313-cp313-win_amd64.whl",
     "https://files.pythonhosted.org/packages/05/73/c4abe620b841b6b791f2edc248f556900667a5a1cf023a6646967ae98335/markupsafe-3.0.3-cp313-cp313-win_amd64.whl",
     15_113, "9a1abfdc021a164803f4d485104931fb8f8c1efd55bc6b748d2f5774e78b62c5"),
    ("py313", "mpmath-1.3.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/43/e3/7d92a15f894aa0c9c4b49b8ee9ac9850d6e63b03c9c32c0367a13ae62209/mpmath-1.3.0-py3-none-any.whl",
     536_198, "a0b2b9fe80bbcd81a6647ff13108738cfb482d481d826cc0e02f5b35e5c88d2c"),
    ("py313", "multivolumefile-0.2.3-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/22/31/ec5f46fd4c83185b806aa9c736e228cb780f13990a9cf4da0beb70025fcc/multivolumefile-0.2.3-py3-none-any.whl",
     17_037, "237f4353b60af1703087cf7725755a1f6fcaeeea48421e1896940cd1c920d678"),
    ("py313", "networkx-3.7-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/7e/cd/fe58041e9011f307c490e3e17dd48cc516448f7c698a3f2d9d9d65d7e6a8/networkx-3.7-py3-none-any.whl",
     2_142_205, "e3fd2c13a7814cee3746340d8d7f8598a67f16a58bf47fb7f8793fab6efca1b0"),
    ("py313", "numpy-2.5.5-cp313-cp313-win_amd64.whl",
     "https://files.pythonhosted.org/packages/45/74/bb9161943fb65caf24e4bb04c788f5c7815e6cb78ac595e7f46781033c82/numpy-2.5.5-cp313-cp313-win_amd64.whl",
     12_573_354, "e0608d1585557b68dcb6a70a41654f7536567960afad79d91752d2863b242b68"),
    ("py313", "packaging-26.4-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/ba/7b/5504f91c9c2733f693d7759e50ede5d27119d4da7e5836c46d3b5ff81d56/packaging-26.4-py3-none-any.whl",
     140_049, "81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2"),
    ("py313", "psutil-7.2.2-cp37-abi3-win_amd64.whl",
     "https://files.pythonhosted.org/packages/b4/90/e2159492b5426be0c1fef7acba807a03511f97c5f86b3caeda6ad92351a7/psutil-7.2.2-cp37-abi3-win_amd64.whl",
     137_737, "eb7e81434c8d223ec4a219b5fc1c47d0417b12be7ea866e24fb5ad6e84b3d988"),
    ("py313", "py7zr-1.1.4-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/96/bd/72bace0bf4025af8ab4bf972394fab466d4b565cdbea805281fbee9a8dbc/py7zr-1.1.4-py3-none-any.whl",
     75_484, "f6f868a457a6bd485b78d26e619045718bcd0b7720a6bf97d5fe86a1523423e8"),
    ("py313", "pybcj-1.0.8-cp313-cp313-win_amd64.whl",
     "https://files.pythonhosted.org/packages/39/f4/04d46f5059af00d2fae6086a7f47ebc23e553900ca75ea2a2e276d3a436c/pybcj-1.0.8-cp313-cp313-win_amd64.whl",
     24_956, "e47d9c655d276200e5d08f7b550097dacc826364b44931f0fbdc0da2e4bdf448"),
    ("py313", "pycryptodomex-3.24.2-cp37-abi3-win_amd64.whl",
     "https://files.pythonhosted.org/packages/21/f9/4363334c762c2463d9d403894e83922959d9392e7cfa15bb1335e790851d/pycryptodomex-3.24.2-cp37-abi3-win_amd64.whl",
     1_825_945, "6e912e3a21061bf8f4ce89223cb46f5e98a6b32420d08d770605891a2be266c6"),
    ("py313", "pyppmd-1.3.1-cp313-cp313-win_amd64.whl",
     "https://files.pythonhosted.org/packages/6c/6d/311d8faca142f39b4d158c94ed7eb237a197d41dd7eb67f53442a7904e04/pyppmd-1.3.1-cp313-cp313-win_amd64.whl",
     46_962, "df8d84ab72381058a964ba66e5e81ed52dbd0b5ad734a5ef8353452983506098"),
    ("py313", "python_chess-1.999-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/38/47/dfebc06e589530691d33c71bc7b3d8d311252b58ae338980fd4327fe77f2/python_chess-1.999-py3-none-any.whl",
     1_401, "93b562f8f1124cb7bf56fb095e18743758e69dc6a028ccda0badcaa5c59d88c8"),
    ("py313", "pyyaml-6.0.4-cp313-cp313-win_amd64.whl",
     "https://files.pythonhosted.org/packages/bd/09/e785d2a9d64de2449cc3aecaa03f1c34670d7a688dc00da7246a858b7e8f/pyyaml-6.0.4-cp313-cp313-win_amd64.whl",
     154_298, "0a3a351f04dc124f9357512bdb80ac37cd1750cf1371da33e7cbb96d80ac865f"),
    ("py313", "setuptools-78.1.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/54/21/f43f0a1fa8b06b32812e0975981f4677d28e0f3271601dc88ac5a5b83220/setuptools-78.1.0-py3-none-any.whl",
     1_256_108, "3e386e96793c8702ae83d17b853fb93d3e09ef82ec62722e61da5cd22376dcd8"),
    ("py313", "setuptools-84.2.1-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/ef/55/6dc6d6bb953bdfc52519a0059592c52b6e3b8ad51cf8256dffceb55b0610/setuptools-84.2.1-py3-none-any.whl",
     876_263, "ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2"),
    ("py313", "sympy-1.14.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/a2/09/77d55d46fd61b4a135c444fc97158ef34a095e5681d0a6c10b75bf356191/sympy-1.14.0-py3-none-any.whl",
     6_299_353, "e091cc3e99d2141a0ba2847328f5479b05d94a6635cb96148ccb3f34671bd8f5"),
    ("py313", "texttable-1.7.4-py2.py3-none-any.whl",
     "https://files.pythonhosted.org/packages/47/71/753e2d02df9ec8f141eaae78b02f3d442cbd50aa41cefafdf44248474613/texttable-1.7.4-py2.py3-none-any.whl",
     10_919, "3ec756f1e7ecec163cbe17ccae24de1f39f3078c0bef6d331b709f42b543e23a"),
    ("py313", "torch-2.15.0+cpu-cp313-cp313-win_amd64.whl",
     "https://download-r2.pytorch.org/whl/cpu/torch-2.15.0%2Bcpu-cp313-cp313-win_amd64.whl",
     126_626_022, "086f79c78c941b428410dc15f898ce2420a4580ae6983ea314692d71ce76c619"),
    ("py313", "tqdm-4.70.1-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/a7/03/921a3d3c75785aca9ebfbfcabfbc3a1be12e2ab5265deb026d55a5a3f83e/tqdm-4.70.1-py3-none-any.whl",
     80_199, "c293e525e6fef9c20e8728fd4612df02a0aa31bb5fe91ecd93e123b1b7bffa73"),
    ("py313", "truststore-0.10.5-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/51/e9/3a7820be2bb0fe53b6bc9c3be26d3d1158004e4c3ab953aa6840b955b1e9/truststore-0.10.5-py3-none-any.whl",
     19_017, "9aaaedaefaf06d8b206278cf8b5012bc897f485a874503501e12d776df78951c"),
    ("py313", "typing_extensions-4.16.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/49/d3/b8441a820a491ddfc024b0b0cf0393375b75ea13866d9c66727e54c2fc80/typing_extensions-4.16.0-py3-none-any.whl",
     45_571, "481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8"),
    ("py313", "wheel-0.48.0-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/2e/29/69cfbb602cd91690c55d38ba9fe53e6a7e76a6fa647bf38f19c138d25449/wheel-0.48.0-py3-none-any.whl",
     33_320, "3217dcc807155e45db462d7ef2431f5ddda0d7273b700d05a67b271ceb1287ab"),
    ("py313", "zstandard-0.25.0-cp313-cp313-win_amd64.whl",
     "https://files.pythonhosted.org/packages/d9/82/b9c06c870f3bd8767c201f1edbdf9e8dc34be5b0fbc5682c4f80fe948475/zstandard-0.25.0-cp313-cp313-win_amd64.whl",
     506_232, "1f830a0dac88719af0ae43b8b2d6aef487d437036468ef3c2ea59c51f9d55fd5"),
]

HF = "https://huggingface.co/UofTCSSLab"
MAIA3_COMMIT = "1e13597c42d4858b7cfd7cfdae01e297263364b2"
MAIA3_MODELS = [  # (size name, huggingface revision, bytes, sha256)
    ("5M", "b6559de2398d7140b985f28fd2c19fb5e47ddabe", 20_968_049, "ba14208b2992d85502f5fb501934abf6aaaeb355e9f3fdf90e326911f562524f"),
    ("23M", "51a0145a8178046f7de23119160b136672deeb2b", 91_799_307, "bce6cd1af5f0399ac7eed33fabb7a6a2ef6193662c2740f262bf93af7bfb3569"),
    ("79M", "a107d6ceb7b298cb04ae1da4edffe2939858b894", 315_651_851, "3fc6181d5db789b45a15305732148757ae74efa3e0028e81ba335b462dac45c2"),
]
DRIVE = "https://drive.usercontent.google.com/download?export=download&confirm=t&id="
MAIA2_WEIGHTS = [  # file names, Drive ids and checksums as published inside maia2 0.11.0 (maia2/model.py)
    ("rapid_model.pt", "1gbC1-c7c0EQOPPAVpGWubezeEW8grVwc", 279_704_570, "65aae8465eed5e65df66a24ea7370715579f9e5435098d06fe18bdb1e267e997"),
    ("blitz_model.pt", "1X-Z4J3PX3MQFJoa8gRt3aL8CIH0PWoyt", 279_704_570, "5090d5d0d49dc29787c08d13febbed5b2da81a18c2ddcd8a90070cd3b43c44b2"),
]
PYTHON312 = ("3.12.10", 26_964_224)  # the last 3.12 release with a Windows installer
FIDE_URL = "https://ratings.fide.com/download/players_list_xml.zip"
PGNMENTOR_PLAYERS = ("Philidor", "DeLaBourdonnais", "Alekhine")
TWIC_FIRST = 1670  # issue of 9 Nov 2026; Lumbra's 11 Nov release holds the earlier ones
TWIC_URL = "https://theweekinchess.com/zips/twic{n}g.zip"
LICHESS = "https://database.lichess.org/broadcast/"
LUMBRA_PAGE = "https://lumbrasgigabase.com/en/download-area-en/#pgn"  # opens at "PGN-files OTB"
LUMBRA_BYTES = 2_570_000_000  # the 11 Nov 2026 release is 2,570,013,439 bytes
LUMBRA_MIN_BYTES = 2_000_000_000

GROUPS = ("python", "wheels", "maia3", "maia2", "fide", "twic", "pgnmentor", "lichess", "lumbra")
DYNAMIC = ("twic", "lichess")


def static_items() -> list[Item]:
    items = [Item("wheels", f"wheels/{folder}/{name}", url, size, sha) for folder, name, url, size, sha in PACKAGES]
    version, size = PYTHON312
    items.append(Item("python", f"python/python-{version}-amd64.exe",
                      f"https://www.python.org/ftp/python/{version}/python-{version}-amd64.exe", size, check="authenticode"))
    items.append(Item("maia3", f"maia3/maia3-{MAIA3_COMMIT[:10]}.zip",
                      f"https://github.com/CSSLab/maia3/archive/{MAIA3_COMMIT}.zip", check="zip"))
    for name, rev, size, sha in MAIA3_MODELS:
        file = f"maia3-{name.lower()}.pt"
        items.append(Item("maia3", f"maia3/models/{file}", f"{HF}/Maia3-{name}/resolve/{rev}/{file}", size, sha))
    for file, drive_id, size, sha in MAIA2_WEIGHTS:
        items.append(Item("maia2", f"maia2/{file}", DRIVE + drive_id, size, sha))
    items.append(Item("fide", "data/fide/players_list_xml.zip", FIDE_URL, check="zip"))
    for player in PGNMENTOR_PLAYERS:
        items.append(Item("pgnmentor", f"data/pgnmentor/{player}.zip",
                          f"https://www.pgnmentor.com/players/{player}.zip", check="zip"))
    return items


class _KeepMethod(urllib.request.HTTPRedirectHandler):
    """urllib turns a redirected HEAD into a GET, which would start downloading. Keep it a HEAD."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.method = req.get_method()
        return new


_OPENER = urllib.request.build_opener(_KeepMethod)


def _open(request: urllib.request.Request):
    return _OPENER.open(request, timeout=60)


def _request(url: str, headers: dict | None = None, method: str = "GET") -> urllib.request.Request:
    return urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})}, method=method)


def _read_text(url: str) -> str:
    with _open(_request(url)) as r:
        return r.read().decode("utf-8", "replace")


def _exists(url: str) -> bool:
    try:
        with _open(_request(url, method="HEAD")) as r:
            return "html" not in r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise


def twic_items(exists=_exists) -> list[Item]:
    """Every weekly issue from TWIC_FIRST until the first one that is not published yet."""
    items = []
    for n in range(TWIC_FIRST, TWIC_FIRST + 200):
        url = TWIC_URL.format(n=n)
        if not exists(url):
            break
        items.append(Item("twic", f"data/twic/twic{n}g.zip", url, check="zip"))
    return items


def lichess_items(read_text=_read_text) -> list[Item]:
    """All monthly broadcast files Lichess lists, with its published checksums."""
    pattern = re.compile(r"lichess_db_broadcast_\d{4}-\d{2}\.pgn\.zst")
    names = sorted(set(pattern.findall(read_text(LICHESS + "list.txt"))))
    sums = {}
    for line in read_text(LICHESS + "sha256sums.txt").splitlines():
        parts = line.split()
        if len(parts) == 2 and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            sums[parts[1].lstrip("*")] = parts[0]
    if not names:
        raise RuntimeError("Lichess's broadcast list came back empty")
    for n in names:   # R37: these get only the size and zstd checks
        if n not in sums:
            print(f"  {n}: no published checksum, so only the zstd format check applies", flush=True)
    # URLs are rebuilt from the validated file name, never taken from the list as they are.
    return [Item("lichess", f"data/lichess-broadcasts/{n}", LICHESS + n, sha256=sums.get(n)) for n in names]


# --------------------------------------------------------------------------- the list


def _bytes(folder: str, torch: bool) -> int:
    return sum(size for f, name, _, size, _ in PACKAGES if f == folder and name.startswith("torch-") == torch)


def rows() -> list[dict]:
    """The single download list (what, source, size), in the order of BUILD_BRIEF E1."""
    def row(milestone, what, source, size, terms, how="script"):
        return {"milestone": milestone, "what": what, "source": source, "bytes": size, "terms": terms, "how": how}

    return [
        row("2", "PyTorch 2.15, CPU build (Python 3.13)", "download.pytorch.org", _bytes("py313", True), "BSD-3"),
        row("2, 3", "Other Python packages for Maia-3 and the data scripts, with PyTorch's helpers", "pypi.org, download.pytorch.org",
            _bytes("py313", False), "open-source licences"),
        row("2", "Maia-3 program code (one fixed version)", "github.com/CSSLab/maia3", 150_000, "AGPL-3.0"),
        row("2", "Maia-3 models: 5M, 23M and a spare 79M", "huggingface.co/UofTCSSLab", sum(m[2] for m in MAIA3_MODELS),
            "model pages point to the code's AGPL-3.0"),
        row("2 (fallback)", "Python 3.12 installer (Maia-2 does not run on 3.13)", "python.org", PYTHON312[1], "PSF"),
        row("2 (fallback)", "PyTorch 2.8, CPU build (Python 3.12)", "download.pytorch.org", _bytes("py312", True), "BSD-3"),
        row("2 (fallback)", "Maia-2 package and the other packages it needs", "pypi.org, download.pytorch.org",
            _bytes("py312", False), "MIT and open-source licences"),
        row("2 (fallback)", "Maia-2 weights: rapid and blitz", "Google Drive (links inside the package)",
            sum(w[2] for w in MAIA2_WEIGHTS), "MIT"),
        row("3", "FIDE player list (XML)", "ratings.fide.com", 51_500_000, "FIDE copyright: use here, do not republish"),
        row("3", "Lumbra's Gigabase, OTB Complete (over-the-board games, all eras)", "lumbrasgigabase.com", LUMBRA_BYTES,
            "CC BY-NC 4.0: credit, no commercial use", "YOU click it"),
        row("3", f"TWIC weekly game files, issue {TWIC_FIRST} onwards", "theweekinchess.com", 7_000_000, "free for personal use only"),
        row("3", "PGN Mentor: Philidor, La Bourdonnais, Alekhine", "pgnmentor.com", 400_000, "free; no licence stated"),
        row("3", "Lichess official broadcast games (monthly files)", "database.lichess.org", 767_000_000, "CC BY-SA 4.0"),
    ]


def human(n: float) -> str:
    if n >= 1e9:
        return f"{n / 1e9:.2f} GB"
    if n >= 1e6:
        return f"{n / 1e6:.0f} MB"
    return "under 1 MB"


def minutes(n: float, mbps: float) -> float:
    return n * 8 / (mbps * 1e6) / 60


def render_markdown() -> str:
    data = rows()
    total = sum(r["bytes"] for r in data)
    manual = sum(r["bytes"] for r in data if r["how"] != "script")
    out = [
        "# Downloads for milestones 2 and 3",
        "",
        f"Generated by `python tools/fetch_downloads.py --markdown`. Sources, sizes and terms were checked on {CHECKED_ON}.",
        "Sizes are download sizes (1 GB = 1,000,000,000 bytes). Files their publishers keep updating will differ a little.",
        "",
        "| # | Milestone | What | Source | Size | Terms | Fetched by |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(data, 1):
        out.append(f"| {i} | {r['milestone']} | {r['what']} | {r['source']} | {human(r['bytes'])} | {r['terms']} | {r['how']} |")
    out += [
        "",
        f"**Total: {human(total)}** ({human(total - manual)} by the script, {human(manual)} clicked by you).",
        f"At 250 Mbps that is about {minutes(total, 250):.0f} minutes; at the normal 30 Mbps about {minutes(total, 30):.0f} minutes. "
        "A slow server can make either longer.",
        "",
        "Unpacked and installed, plan for about 30 GB of free disk space.",
        "",
        "## Run it",
        "",
        "```powershell",
        ".\\.venv\\Scripts\\python.exe tools\\fetch_downloads.py",
        "```",
        "",
        "Files go to `X:\\Moodfish\\downloads` (change with `--dest`). It is safe to stop",
        "and run again: finished files are skipped and partial ones resume. At the end it says what is still missing and",
        "checks that the Python packages are complete.",
        "",
        "**The one manual step (row 10).** The script opens Lumbra's download page. Under *PGN-files OTB*, press",
        "**Download** on **OTB Complete**, read and accept the licence if you agree to it, and save the file into",
        "`X:\\Moodfish\\downloads\\data\\lumbra` (if your browser saves it to Downloads, move it there when it finishes).",
        "Start it first, so it downloads while the script fetches the rest.",
        "",
        "## Not included",
        "",
        "- Stockfish 19: already installed.",
        "- ROCm PyTorch for training: milestone 6, in a separate top-up (E1).",
        "- PyInstaller: milestone 4.",
        "- Lumbra's online games and Lichess's full monthly databases: not needed.",
        "- TWIC's older issues: already inside Lumbra's Gigabase.",
        "",
    ]
    return "\n".join(out)


# --------------------------------------------------------------------------- downloading


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def signed_by_python(path: Path) -> bool:
    if sys.platform != "win32":
        return True
    command = ("$s = Get-AuthenticodeSignature -LiteralPath $env:FETCH_FILE; "
               "if ($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -like '*Python Software Foundation*') { exit 0 } else { exit 1 }")
    try:
        return subprocess.run(["powershell", "-NoProfile", "-Command", command],
                              env=dict(os.environ, FETCH_FILE=str(path)), capture_output=True, timeout=60).returncode == 0
    except subprocess.TimeoutExpired:
        return False   # treated as not signed, so the file is reported, not used (R13)


def is_zstd(head: bytes) -> bool:
    """A normal zstd frame, or the "skippable" frame that Lichess's files start with."""
    if len(head) < 4:
        return False
    return head[:4] == b"\x28\xb5\x2f\xfd" or (0x50 <= head[0] <= 0x5F and head[1:4] == b"\x2a\x4d\x18")


def problem_with(path: Path, item: Item) -> str | None:
    """Why this file is not acceptable, or None if it is fine."""
    size = path.stat().st_size
    if size == 0:
        return "the file is empty"
    if item.size is not None and size != item.size:
        return f"size is {size:,} bytes, expected {item.size:,}"
    if item.sha256 and sha256_of(path) != item.sha256:
        return "checksum does not match the published one"
    if item.check == "zip":
        try:
            with zipfile.ZipFile(path) as z:
                if z.testzip() is not None:
                    return "the zip file is damaged"
        except (zipfile.BadZipFile, OSError):
            return "not a valid zip file"
    if item.check == "authenticode" and not signed_by_python(path):
        return "not signed by the Python Software Foundation"
    if item.path.endswith(".zst") and not item.sha256:
        with open(path, "rb") as f:
            if not is_zstd(f.read(4)):
                return "not a zstd file"
    return None


class Fetcher:
    def __init__(self, dest: Path, attempts: int = 5, wait: float = 3.0):
        self.dest = dest
        self.attempts = attempts
        self.wait = wait
        self.received = 0
        self._lock = threading.Lock()
        self._hosts: dict[str, threading.Semaphore] = {}

    def _slot(self, url: str) -> threading.Semaphore:
        host = urllib.parse.urlsplit(url).netloc
        with self._lock:
            return self._hosts.setdefault(host, threading.Semaphore(2))  # at most 2 at once per server

    def fetch(self, item: Item) -> str:
        """Download one item. Returns "already" or "downloaded"; raises RuntimeError otherwise."""
        target = self.dest / item.path
        if target.exists():
            if problem_with(target, item) is None:
                return "already"
            target.unlink()
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        last = "unknown error"
        with self._slot(item.url):
            for attempt in range(1, self.attempts + 1):
                try:
                    self._receive(item, part)
                    last = problem_with(part, item)
                    if last is None:
                        part.replace(target)
                        return "downloaded"
                    part.unlink()  # complete but wrong: start again from nothing
                except urllib.error.HTTPError as e:
                    last = f"server said {e.code} {e.reason}"
                    if e.code == 416:
                        part.unlink(missing_ok=True)
                    elif e.code in (401, 403, 404):
                        break
                except (OSError, http.client.HTTPException, ValueError) as e:
                    last = f"{type(e).__name__}: {e}"  # keep the partial file and resume
                if attempt < self.attempts:
                    time.sleep(self.wait * attempt)
        raise RuntimeError(last)

    def _receive(self, item: Item, part: Path) -> None:
        have = part.stat().st_size if part.exists() else 0
        if item.size is not None:
            if have == item.size:
                return
            if have > item.size:
                have = 0
        headers = {"Range": f"bytes={have}-"} if have else {}
        with _open(_request(item.url, headers)) as r:
            if "text/html" in r.headers.get("Content-Type", ""):
                raise ValueError("the server sent a web page instead of the file (a limit or a sign-in page?)")
            resumed = bool(have) and r.status == 206
            length = r.headers.get("Content-Length")
            with open(part, "ab" if resumed else "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
                    with self._lock:
                        self.received += len(chunk)
        # read() ends quietly if a connection drops, so compare with what the server announced.
        if length is not None:
            expected = int(length) + (have if resumed else 0)
            if part.stat().st_size < expected:
                raise ConnectionError(f"connection dropped at {part.stat().st_size:,} of {expected:,} bytes")


def lumbra_file(dest: Path) -> Path | None:
    folder = dest / "data" / "lumbra"
    if not folder.is_dir():
        return None
    for path in folder.glob("*.7z"):
        with open(path, "rb") as f:
            if f.read(6) == b"7z\xbc\xaf\x27\x1c" and path.stat().st_size >= LUMBRA_MIN_BYTES:
                return path
    return None


def package_check(dest: Path) -> list[str]:
    """Ask pip, offline, whether the downloaded files are enough to install everything later."""
    sets = [("py313", "3.13", "cp313", ["torch==2.15.0+cpu", "huggingface-hub", "numpy", "python-chess", "py7zr",
                                        "zstandard", "setuptools", "wheel"]),
            ("py312", "3.12", "cp312", ["torch==2.8.0+cpu", "maia2==0.11.0"])]
    problems = []
    for folder, version, abi, wanted in sets:
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [sys.executable, "-m", "pip", "install", "--dry-run", "--no-index", "--ignore-installed",
                   "--find-links", str(dest / "wheels" / folder), "--only-binary=:all:", "--python-version", version,
                   "--platform", "win_amd64", "--implementation", "cp", "--abi", abi, "--target", tmp, *wanted]
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
            except subprocess.TimeoutExpired:
                problems.append(f"{folder}: pip did not finish within 10 minutes")
                continue
            if p.returncode != 0:
                errors = [line for line in p.stderr.splitlines() if line.startswith("ERROR")]
                problems.append(f"{folder}: {errors[0] if errors else 'pip could not resolve the packages'}")
    return problems


def default_dest() -> Path:
    return Path(REPO.anchor) / "Moodfish" / "downloads" if sys.platform == "win32" else Path.home() / "Moodfish" / "downloads"


def gather(groups: set[str]) -> tuple[list[Item], list[str]]:
    items = [i for i in static_items() if i.group in groups]
    problems = []
    for group, build in (("twic", twic_items), ("lichess", lichess_items)):
        if group in groups:
            try:
                items += build()
            except (OSError, RuntimeError, http.client.HTTPException) as e:
                problems.append(f"{group}: could not read the file list ({e})")
    return items, problems


def check_sources(groups: set[str]) -> int:
    """Ask each server about its files without downloading them."""
    items, problems = gather(groups)

    def probe(item: Item) -> str | None:
        ranged = "drive.usercontent" in item.url
        try:
            req = _request(item.url, {"Range": "bytes=0-0"} if ranged else {}, "GET" if ranged else "HEAD")
            with _open(req) as r:
                total = r.headers.get("Content-Range", "").rpartition("/")[2] if ranged else r.headers.get("Content-Length")
                if "text/html" in r.headers.get("Content-Type", ""):
                    return f"{item.path}: the server answers with a web page"
                if item.size is not None and total and int(total) != item.size:
                    return f"{item.path}: the server reports {int(total):,} bytes, expected {item.size:,}"
        except (OSError, http.client.HTTPException, ValueError) as e:
            return f"{item.path}: {e}"
        return None

    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        problems += [p for p in pool.map(probe, items) if p]
    print(f"Checked {len(items)} files: {len(problems)} problem(s). Nothing was downloaded.")
    for p in problems:
        print("  " + p)
    if "lumbra" in groups:
        print("  (Lumbra's file is not probed: its site checks for automation. Open the page to see it.)")
    return 1 if problems else 0


def write_manifest(dest: Path, record: list[dict]) -> None:
    """R37: merge this run's files into manifest.json, so files fetched by an earlier run (another --only group) stay listed."""
    path = dest / "manifest.json"
    files: dict[str, dict] = {}
    if path.exists():
        try:
            files = {f["path"]: f for f in json.loads(path.read_text(encoding="utf-8")).get("files", []) if "path" in f}
        except (ValueError, AttributeError, TypeError):
            print(f"  {path} could not be read, so it is written again from this run only", flush=True)
            files = {}
    files.update({f["path"]: f for f in record})
    path.write_text(json.dumps({"fetched": time.strftime("%Y-%m-%d %H:%M"), "files": [files[k] for k in sorted(files)]}, indent=1),
                    encoding="utf-8")


def download(dest: Path, groups: set[str], jobs: int, open_browser: bool) -> int:
    dest.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(dest).free
    if free < 12e9:
        print(f"Warning: only {free / 1e9:.0f} GB free on this drive; plan for about 30 GB once unpacked.")
    if "lumbra" in groups and lumbra_file(dest) is None:
        folder = dest / "data" / "lumbra"
        folder.mkdir(parents=True, exist_ok=True)
        print("\nDO THIS FIRST (it cannot be scripted):")
        print(f"  1. On the page {LUMBRA_PAGE}")
        print("  2. press Download on 'OTB Complete', and accept the licence if you agree to it,")
        print(f"  3. save the file into {folder}\n")
        if open_browser:
            webbrowser.open(LUMBRA_PAGE)

    items, problems = gather(groups)
    known = sum(i.size or 0 for i in items)
    print(f"Fetching {len(items)} files into {dest}, {jobs} at a time.")
    if known >= 1e6:
        print(f"  Files with a known size add up to {human(known)}; the game files and lists come on top.")
    fetcher = Fetcher(dest)
    done: list[Item] = []
    started = time.time()
    stop = threading.Event()

    def progress():
        while not stop.wait(10):
            rate = fetcher.received * 8 / max(time.time() - started, 1) / 1e6
            print(f"    ... {human(fetcher.received)} received, {len(done)}/{len(items)} files done, {rate:.0f} Mbps", flush=True)

    threading.Thread(target=progress, daemon=True).start()
    # Largest first, so a big file is not left running alone at the end.
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        futures = {pool.submit(fetcher.fetch, i): i for i in sorted(items, key=lambda i: -(i.size or 0))}
        for future in concurrent.futures.as_completed(futures):
            item = futures[future]
            try:
                status = future.result()
                done.append(item)
                print(f"  {'have it' if status == 'already' else 'done'}: {item.path}", flush=True)
            except Exception as e:  # report and carry on with the rest
                problems.append(f"{item.path}: {e}")
                print(f"  FAILED: {item.path}: {e}", flush=True)
    stop.set()

    record = [{"path": i.path, "url": i.url, "bytes": (dest / i.path).stat().st_size,
               "sha256": i.sha256 or sha256_of(dest / i.path)} for i in done]
    write_manifest(dest, record)
    if "wheels" in groups and not any(p.startswith("wheels/") for p in problems):
        print("Checking that the Python packages are complete...")
        problems += package_check(dest)
    if "lumbra" in groups and lumbra_file(dest) is None:
        waiting = [p for p in (Path.home() / "Downloads").glob("*.7z") if p.stat().st_size >= LUMBRA_MIN_BYTES]
        hint = f" It may be here: {waiting[0]} (move it)." if waiting else ""
        problems.append(f"Lumbra's file is not in {dest / 'data' / 'lumbra'} yet.{hint}")

    print(f"\nFinished in {(time.time() - started) / 60:.1f} minutes: {len(done)} of {len(items)} files ready.")
    if problems:
        print("STILL MISSING (run the script again to retry):")
        for p in problems:
            print("  " + p)
        return 1
    print("Everything is there and verified. You can go back to the slower connection.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fetch the downloads for Moodfish milestones 2 and 3.")
    ap.add_argument("--dest", type=Path, default=default_dest(), help="download folder, outside the repository")
    ap.add_argument("--only", default=",".join(GROUPS), help=f"comma-separated groups: {', '.join(GROUPS)}")
    ap.add_argument("--jobs", type=int, default=6, help="files downloaded at the same time")
    ap.add_argument("--no-browser", action="store_true", help="do not open Lumbra's page")
    ap.add_argument("--list", action="store_true", help="show the download list and stop (no network)")
    ap.add_argument("--markdown", action="store_true", help="write tools/DOWNLOADS.md and stop (no network)")
    ap.add_argument("--check", action="store_true", help="check the sources without downloading")
    args = ap.parse_args(argv)
    groups = {g.strip() for g in args.only.split(",") if g.strip()}
    if groups - set(GROUPS):
        ap.error(f"unknown group(s): {', '.join(sorted(groups - set(GROUPS)))}")
    if args.list:
        print(render_markdown())
        return 0
    if args.markdown:
        (REPO / "tools" / "DOWNLOADS.md").write_text(render_markdown(), encoding="utf-8", newline="\n")
        print("wrote tools/DOWNLOADS.md")
        return 0
    if args.check:
        return check_sources(groups)
    dest = args.dest.resolve()
    if dest == REPO or REPO in dest.parents:
        ap.error("--dest must be outside the repository (downloads are never committed)")
    try:
        return download(dest, groups, max(1, args.jobs), not args.no_browser)
    except KeyboardInterrupt:
        print("\nStopped. Run the script again to carry on where it left off.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
