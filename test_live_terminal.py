# runs the real program in a terminal of 122x37, moves the pointer, opens the chooser, resizes, quits
import pty,os,time,select,struct,fcntl,termios,re,sys
pid,fd=pty.fork()
if pid==0:
    os.environ.update(TERM="xterm-256color",TOKEN_MONITOR_NO_AGENT="1"); os.execvp("python3",["python3","live.py"])
def size(c,r): fcntl.ioctl(fd,termios.TIOCSWINSZ,struct.pack("HHHH",r,c,0,0))
size(122,37)
def rd(t):
    b=b"";e=time.time()+t
    while time.time()<e:
        if select.select([fd],[],[],.05)[0]:
            try: b+=os.read(fd,65536)
            except OSError: break
    return b
rd(2); a=rd(10); cpu=open(f"/proc/{pid}/stat").read().split(); print(f"{len(a)/10/1024:.1f} KB/s, rows/s {a.count(b';1H')/10:.1f}, cpu s after 12 s {(int(cpu[13])+int(cpu[14]))/100}")
os.write(fd,b"\x1b[<35;80;14M"); b=rd(.3); print("hover shown", b"tokens in" in b); b=rd(4); print("still shown after 4 s (nothing removed it)", b"Tokens a day" not in b)
os.write(fd,b"e"); b=rd(.3); print("chooser", b"Engine and context" in b); os.write(fd,b"\x1b[B\r"); b=rd(.4); print("asks first", b"y = yes" in b); os.write(fd,b"n\x1b"); b=rd(.4)
size(100,30); b=rd(1); print("resize", b"\x1b[2J" in b)
os.write(fd,b"q"); b=rd(1); print("quit restores screen", b"\x1b[?1049l" in b, os.waitpid(pid,0)[1])
