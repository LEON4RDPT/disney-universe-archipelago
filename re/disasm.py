r"""Disassemble the dump at an address.

    python -I re\disasm.py 0xa60af0            # 40 instructions
    python -I re\disasm.py 0xa60af0 100 --func # 100 instructions, stop at the first ret
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from img import disasm

addr = int(sys.argv[1], 16)
count = int(sys.argv[2]) if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else 40
print("\n".join(disasm(addr, count, stop_at_ret="--func" in sys.argv)))
