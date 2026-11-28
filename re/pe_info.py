import pefile,sys
pe=pefile.PE(sys.argv[1])
print(hex(pe.OPTIONAL_HEADER.ImageBase), hex(pe.OPTIONAL_HEADER.AddressOfEntryPoint), pe.FILE_HEADER.Machine)
for s in pe.sections: print(s.Name.rstrip(b'\0'), hex(s.VirtualAddress), hex(s.Misc_VirtualSize), hex(s.SizeOfRawData), round(s.get_entropy(),2))
