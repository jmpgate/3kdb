#!/usr/bin/env python3
"""Offline tests for the Section Z push bot (sectionz-cable + chars/cable/szc.tin).

Runs a fake Section Z game on 127.0.0.1 and drives a real tt++ 2.02.61 that reads the real
common/room.tin, common/bot/generic.tin, modules/map/maphelper.tin, chars/cable/szc.tin and the
bot file (path replaced per scenario). Nothing connects to 3k.org.
Run it from a throwaway copy, never from ~/mud itself (it deletes chars/cable/private/szc_data.tin):
  rm -rf /tmp/szctest/repo && mkdir -p /tmp/szctest/repo/chars/cable /tmp/szctest/repo/modules/map /tmp/szctest/repo/common/bot/bots
  cd ~/mud && cp modules/map/maphelper.tin /tmp/szctest/repo/modules/map/ && cp common/room.tin /tmp/szctest/repo/common/
  cp common/bot/generic.tin /tmp/szctest/repo/common/bot/ && cp common/bot/bots/sectionz-cable.tin /tmp/szctest/repo/common/bot/bots/
  cp chars/cable/szc.tin /tmp/szctest/repo/chars/cable/ && cd /tmp/szctest/repo && python3 ~/mud/chars/cable/tests/szc_suite.py [scenario ...]
About 4 minutes, light CPU. Port 39931 on 127.0.0.1.
"""
import os, re, socket, subprocess, sys, threading, time

REPO = os.getcwd()
if os.path.exists(os.path.join(REPO, '.git')) or not os.path.exists(os.path.join(REPO, 'common/room.tin')):
    sys.exit('Run this from a COPY of the repo (it deletes chars/cable/private/szc_data.tin there), see the header.')
PORT = 39931
ANSI = re.compile(r'\x1b\[[0-9;?>=]*[a-zA-Z]|\x1b[=>]|\x1b\][^\x07]*\x07')
OPP = {'n': 's', 's': 'n', 'e': 'w', 'w': 'e', 'u': 'd', 'd': 'u'}


class Mob:
    def __init__(self, long, target, moves_on=None, immune=False, wander_after_blocks=None, count=1):
        self.long, self.target = long, target
        self.short = re.sub(r'^(A|An|The) ', '', long)
        self.moves_on, self.immune, self.wander = moves_on, immune, wander_after_blocks
        self.count = count
        self.casts = 0
        self.blocks = 0


class Game:
    def __init__(self, rooms, start, stam=(1000, 1000), su_cost=10, regen=0.0):
        self.rooms, self.pos = rooms, start
        self.cur, self.max = stam
        self.su_cost, self.regen = su_cost, regen
        self.log = []          # (t, line received)
        self.t0 = time.time()
        self.conn = None
        self.lock = threading.Lock()

    def send(self, text):
        if self.conn:
            try:
                self.conn.sendall(text.encode())
            except OSError:
                pass

    def room_text(self):
        r = self.rooms[self.pos]
        ex = ','.join(r['exits'].keys())
        out = '-R-_%s (%s)-R-_\n' % (r['short'], ex)
        for m in r['mobs']:
            out += '-M-_%s%s.\n' % (m.long, ' {%d}' % m.count if m.count > 1 else '')
        return out

    def stat(self):
        return 'STAT %d/%d\n' % (self.cur, self.max)

    def handle(self, line):
        with self.lock:
            self.log.append((time.time() - self.t0, line))
            r = self.rooms[self.pos]
            cmd = line.strip()
            out = ''
            if cmd in ('glance', 'l', 'look'):
                out = self.room_text()
            elif cmd.startswith('[su'):
                self.cur -= self.su_cost
                parts = cmd.split()
                tgt = parts[1].lower() if len(parts) > 1 else ''
                mob = next((m for m in r['mobs'] if m.target == tgt), None)
                if not mob:
                    out = 'You need a target for this ability.\n'
                elif mob.immune:
                    out = '%s is immune to your suggestion!\n' % mob.short
                else:
                    mob.casts += 1
                    out = '%s looks confused for a moment.\n' % mob.short
                    if mob.moves_on and mob.casts >= mob.moves_on:
                        out += '%s leaves west.\n' % mob.short
                        mob.count -= 1
                        mob.casts = 0
                        if mob.count <= 0:
                            r['mobs'].remove(mob)
                    else:
                        out += '%s bumps into a wall and stands around looking puzzled.\n' % mob.short
            elif cmd.startswith('kill ') or cmd.startswith('mka '):
                tgt = cmd.split()[1].lower()
                mob = next((m for m in r['mobs'] if m.target == tgt), None)
                if not mob:
                    out = 'Attack what?\n'
                else:
                    mob.count -= 1
                    if mob.count <= 0:
                        r['mobs'].remove(mob)
                    out = 'Attacking %s\nYou destroyed %s.\n%s is dead.\n----- BOT REGISTERED KILL -----\n' % (mob.short, mob.short, mob.short)
            elif cmd in r['exits'] or cmd in OPP:
                if cmd not in r['exits']:
                    out = 'You cannot go %s.\n' % cmd
                elif r['mobs']:
                    m = r['mobs'][0]
                    m.blocks += 1
                    out = 'The %s will not let you pass!\n' % m.short
                    if m.wander and m.blocks >= m.wander:
                        out += '%s leaves north.\n' % m.short
                        r['mobs'].remove(m)
                else:
                    self.pos = r['exits'][cmd]
                    out = self.room_text()
            else:
                out = ''
            self.send(out + self.stat() + '>\n')

    def regen_loop(self, stop):
        while not stop.is_set():
            time.sleep(1)
            with self.lock:
                if self.regen and self.cur < self.max:
                    self.cur = min(self.max, self.cur + self.regen)
                self.send(self.stat())

    def serve(self, stop):
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(('127.0.0.1', PORT))
        s.listen(1)
        s.settimeout(1)
        while not stop.is_set():
            try:
                c, _ = s.accept()
                break
            except socket.timeout:
                continue
        else:
            s.close()
            return
        self.conn = c
        self.send('Welcome to the fake Section Z.\n' + self.stat() + '>\n')
        buf = b''
        c.settimeout(0.5)
        while not stop.is_set():
            try:
                d = c.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            if not d:
                break
            buf += d
            while b'\n' in buf:
                ln, buf = buf.split(b'\n', 1)
                self.handle(ln.decode(errors='replace').rstrip('\r'))
        c.close()
        s.close()

    def cmds(self, prefix):
        return [(t, l) for t, l in self.log if l.startswith(prefix)]


def chain(vnums, dirs):
    """Linear rooms: vnums[i] --dirs[i]--> vnums[i+1], with way back."""
    edges = []
    for i, d in enumerate(dirs):
        edges.append((vnums[i], d, vnums[i + 1]))
        edges.append((vnums[i + 1], OPP[d], vnums[i]))
    return edges


def build_rooms(vnums, edges, mobs):
    rooms = {v: {'short': 'Section %d' % v, 'exits': {}, 'mobs': list(mobs.get(v, []))} for v in vnums}
    for a, d, b in edges:
        rooms[a]['exits'][d] = b
    return rooms


def run(name, vnums, edges, path, mobs, steps, settings='', stam=(1000, 1000), su_cost=10, regen=0.0,
        secs=40, pre=''):
    rooms = build_rooms(vnums, edges, mobs)
    g = Game(rooms, vnums[0], stam, su_cost, regen)
    # bot file copy with the scenario path
    bot = open(os.path.join(REPO, 'common/bot/bots/sectionz-cable.tin')).read()
    bot = re.sub(r'#var \{bot\[path\]\} \{[^}]*\}', '#var {bot[path]} {%s}' % path, bot)
    open(os.path.join(REPO, 'common/bot/bots/szctest.tin'), 'w').write(bot)
    mapl = ''.join('#map goto {%d} {dig}\n#map goto {%d} {dig}\n#map goto {%d}\n#map dig {%s} {%d}\n' % (b, a, a, d, b) for a, d, b in edges)
    tin = """#session t 127.0.0.1 %d
#var user cable
#var guild psicorps
#var check_death 0
#var botResume 0
#var mob_kill_action 0
#var idle_flag 0
#var incombat 0
#var collector[items] 0
#var actions_stacked 0
#var debug[bot] 0
#function thousandsFormatNumber {#return %%0}
#alias .pre_bot_check {#nop}
#alias .pre_fight_check {#nop}
#alias _update_caption_data {#nop}
#alias update_xp {#nop}
#action {^STAT %%d/%%d} {#var my[gp2][current] %%1;#var my[gp2][max] %%2} {1}
#read common/room.tin
#read modules/map/maphelper.tin
#read chars/cable/szc.tin
%s
#map create 2000
%s#map goto %d
%s
#var bot[alias] szctest
#delay 2 {#read common/bot/bots/szctest.tin;..}
""" % (PORT, settings, mapl, vnums[0], pre)
    open(os.path.join(REPO, 'szctest_%s.tin' % name), 'w').write(tin)
    stop = threading.Event()
    th = threading.Thread(target=g.serve, args=(stop,), daemon=True)
    th.start()
    rg = threading.Thread(target=g.regen_loop, args=(stop,), daemon=True)
    rg.start()
    out = os.path.join(REPO, 'szctest_%s.out' % name)
    if os.path.exists(out):
        os.remove(out)
    env = dict(os.environ, HOME=os.path.join(REPO, 'home'), TERM='xterm-256color')
    os.makedirs(env['HOME'], exist_ok=True)
    p = subprocess.Popen(['script', '-qfec', 'stty rows 60 cols 220; timeout %d tt++ -G szctest_%s.tin' % (secs, name), out],
                         stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=REPO, env=env)

    def text():
        try:
            return ANSI.sub('', open(out, errors='replace').read()).replace('\r', '')
        except OSError:
            return ''

    def wait_for(pat, timeout=25):
        end = time.time() + timeout
        while time.time() < end:
            if re.search(pat, text()):
                return True
            time.sleep(0.3)
        return False

    def typ(s):
        p.stdin.write((s + '\r').encode())
        p.stdin.flush()

    ctx = {'g': g, 'text': text, 'wait_for': wait_for, 'type': typ, 'notes': []}
    try:
        steps(ctx)
    finally:
        time.sleep(1)
        try:
            typ('#end')
        except OSError:
            pass
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
        stop.set()
        th.join(3)
        with open(os.path.join(REPO, 'szctest_%s.srv' % name), 'w') as f:
            for t, l in g.log:
                f.write('%7.2f %s\n' % (t, l))
    return g, text(), ctx


RESULTS = []


def check(name, cond, msg):
    RESULTS.append((name, bool(cond), msg))
    print('%s %-10s %s' % ('PASS' if cond else 'FAIL', name, msg))


def bursts(g, prefix='[su'):
    """Group casts sent within 0.5s of each other."""
    out = []
    for t, l in g.cmds(prefix):
        if out and t - out[-1][-1][0] < 0.5:
            out[-1].append((t, l))
        else:
            out.append([(t, l)])
    return out


def complete(g):
    return any('Bot Complete' in l for _, l in g.log)


def round_gaps_ok(g):
    """Every command after a cast burst comes at least 2 seconds after the burst."""
    ok = True
    log = g.log
    for b in bursts(g):
        tb = b[-1][0]
        for t, l in log:
            if tb < t < tb + 1.9 and not l.startswith('[su') and l.strip():
                ok = False
    return ok


def s_push3():
    v = [101, 102, 103]
    g, out, _ = run('push3', v, chain(v, ['e', 'e']), 'e;e',
                    {102: [Mob('A Leago', 'leago', moves_on=4)]},
                    lambda c: c['wait_for'](r'Bot finished', 25) and (c['type']('szstatus'), time.sleep(1.5)),
                    pre='szlearn')
    b = bursts(g)
    check('push3', re.search(r'szlearn\| Leago leaves west', out) and re.search(r'szlearn leago in 102, ST \d+ to \d+, conf 2 leave 1 bump 1', out), 'szlearn prints the raw lines and counts after each round')
    check('push3', 'Leago leaves west' in open(os.path.join(REPO, 'chars/cable/private/szlearn.log')).read(), 'szlearn also writes chars/cable/private/szlearn.log')
    check('push3', re.search(r'szc: room 103 .* exits 1 stamina \d+% hold 0', out) and 'no push running' in out, 'szstatus shows room, exits, stamina and push state')
    check('push3', len(g.cmds('[su')) == 4, 'mob that clears after 3 failed casts: 4 casts sent (%d)' % len(g.cmds('[su')))
    check('push3', [len(x) for x in b] == [2, 2], 'two casts per round, two rounds %s' % [len(x) for x in b])
    check('push3', len(b) == 2 and b[1][0][0] - b[0][-1][0] >= 2.0, 'rounds 2 seconds apart')
    check('push3', not g.cmds('kill') and not g.cmds('mka'), 'no kill sent')
    check('push3', complete(g), 'bot walked on and finished')
    check('push3', round_gaps_ok(g), 'nothing else sent in the round of a cast burst')
    return out


def s_sticky6():
    v = [201, 202, 203]

    def steps(c):
        ok = c['wait_for'](r'SZ PUSH WAITING', 25)
        c['notes'].append(ok)
        n0 = len(c['g'].log)
        time.sleep(6)
        c['notes'].append(len(c['g'].log) == n0)
        c['notes'].append(len(re.findall(r'SZ PUSH WAITING', c['text']())))
        c['type']('szmore')
        c['wait_for'](r'Bot finished', 20)
        time.sleep(1)
        c['type']('szreport')
        time.sleep(1.5)
    g, out, ctx = run('sticky6', v, chain(v, ['e', 'e']), 'e;e',
                      {202: [Mob('A Leago', 'leago', moves_on=6)]}, steps,
                      settings='#var sz_prompt_repeat 2')
    check('sticky6', ctx['notes'][0], 'cap of 4 reached on unmarked room: prompt shown')
    check('sticky6', ctx['notes'][1], 'while waiting nothing is sent (no kill, no cast, no step)')
    check('sticky6', ctx['notes'][2] >= 2, 'prompt repeats while waiting (%d times)' % ctx['notes'][2])
    check('sticky6', len(g.cmds('[su')) == 6, 'szmore cast on, moved on cast 6 (%d casts)' % len(g.cmds('[su')))
    check('sticky6', not g.cmds('kill'), 'no kill sent')
    check('sticky6', complete(g), 'bot finished')
    check('sticky6', re.search(r'^202 +leago +push +auto +1 +6 +1 +0 +6 ', out, re.M), 'szreport row 202 leago shows 6 casts, max 6')
    return out


def s_skip():
    v = [401, 402, 403, 404]

    def steps(c):
        c['notes'].append(c['wait_for'](r'SZ PUSH WAITING', 25))
        c['type']('szskip')
        c['wait_for'](r'Bot finished', 25)
    g, out, ctx = run('skip', v, chain(v, ['e', 'e', 'e']), 'e;e;e',
                      {402: [Mob('A Leago', 'leago', wander_after_blocks=2)]}, steps,
                      settings='#var sz_skip_wait 3')
    check('skip', ctx['notes'][0], 'mob that never moves: prompt after cap')
    check('skip', len(g.cmds('[su')) == 4, 'only 4 casts, none after szskip (%d)' % len(g.cmds('[su')))
    check('skip', not g.cmds('kill'), 'szskip sends no kill')
    check('skip', len([1 for _, l in g.log if l == 'e']) >= 4, 'step retried after the block (%d e sent)' % len([1 for _, l in g.log if l == 'e']))
    check('skip', complete(g), 'bot finished once the mob wandered off')
    return out


def s_killmark():
    v = [301, 302, 303]

    def steps(c):
        c['notes'].append(c['wait_for'](r'SZ PUSH WAITING', 25))
        time.sleep(3)
        c['notes'].append(not c['g'].cmds('kill'))
        c['type']('szkill')
        c['wait_for'](r'Bot finished', 20)
    g, out, ctx = run('killmark', v, chain(v, ['e', 'e']), 'e;e',
                      {302: [Mob('A Leago', 'leago')]}, steps)
    check('killmark', ctx['notes'][0] and ctx['notes'][1], 'never-moving mob: prompt and no kill before an answer')
    check('killmark', len(g.cmds('kill leago')) == 1, 'szkill kills it')
    check('killmark', complete(g), 'bot resumed and finished')
    data = open(os.path.join(REPO, 'chars/cable/private/szc_data.tin')).read()
    check('killmark', re.search(r'\{302\}\s*\{\s*\{leago\}\s*\{\s*\{action\} \{kill\}', data) and 'manual' in data, 'mark saved to chars/cable/private/szc_data.tin')
    return out


def s_names_deadend():
    v = [501, 502, 503, 504]
    edges = [(501, 'e', 502), (502, 'w', 501), (502, 's', 503), (503, 'n', 502), (502, 'e', 504), (504, 'w', 502)]
    g, out, _ = run('names', v, edges, 'e;s;n;e',
                    {502: [Mob('Galga', 'galga', moves_on=1)], 503: [Mob('A Leago', 'leago', moves_on=1)]},
                    lambda c: c['wait_for'](r'Bot finished', 30),
                    pre='szmark push soldier')
    check('names', not g.cmds('[su'), 'no casts at all (%d)' % len(g.cmds('[su')))
    check('names', len(g.cmds('kill galga')) == 1, 'always-kill name galga killed')
    check('names', len(g.cmds('kill leago')) == 1, 'mob in the one-exit room killed')
    check('names', complete(g), 'bot finished')
    return out


def s_persist():
    v = [301, 302, 303]

    def steps(c):
        c['wait_for'](r'Bot finished', 25)
        c['type']('szreport')
        time.sleep(1.5)
    g, out, _ = run('persist', v, chain(v, ['e', 'e']), 'e;e',
                    {302: [Mob('A Leago', 'leago', moves_on=1)]}, steps)
    check('persist', not g.cmds('[su') and len(g.cmds('kill leago')) == 1, 'fresh tt++: room marked kill earlier kills with no casts')
    check('persist', re.search(r'^302 +leago +kill +manual', out, re.M), 'szreport shows the manual kill mark')
    check('persist', re.search(r'^501 +soldier +push +manual', out, re.M), 'szreport shows the szmark push from another run')
    check('persist', re.search(r'^102 +leago +push +auto +1 +4 +1', out, re.M), 'szreport shows the auto record from push3')
    rows = re.findall(r'^(\d+) +(\S+) +(push|kill) +(auto|manual) +\d+ +\d+ +\d+ +\d+ +(\d+)', out, re.M)
    mx = [int(r[4]) for r in rows]
    check('persist', mx == sorted(mx, reverse=True) and len(rows) >= 5, 'szreport sorted by casts needed, most first %s' % mx)
    return out


def s_stamina():
    v = [701, 702, 703]

    def steps(c):
        c['wait_for'](r'Bot finished', 40)
    g, out, _ = run('stamina', v, chain(v, ['e', 'e']), 'e;e',
                    {702: [Mob('A Leago', 'leago', moves_on=4)]}, steps,
                    stam=(450, 1000), su_cost=120, regen=25, secs=60)
    b = bursts(g)
    hold = re.search(r'stamina (\d+)% now, (\d+)% after the next casts, below 30%, holding until 60%', out)
    res = re.search(r'stamina (\d+)%, resuming', out)
    check('stamina', hold, 'low stamina stops casting (%s)' % (hold.group(0) if hold else 'no hold message'))
    check('stamina', res and int(res.group(1)) >= 60, 'resumes only at 60 percent or more (%s)' % (res.group(0) if res else 'none'))
    check('stamina', len(b) == 2 and b[1][0][0] - b[0][-1][0] > 8, 'no casts while holding, gap %.1fs' % (b[1][0][0] - b[0][-1][0] if len(b) == 2 else -1))
    check('stamina', len(g.cmds('[su')) == 4 and complete(g), 'push finished after the hold')
    return out


def s_immune():
    v = [801, 802, 803]

    def steps(c):
        c['notes'].append(c['wait_for'](r'SZ PUSH WAITING.*immune', 25))
        time.sleep(2)
        c['notes'].append(not c['g'].cmds('kill'))
        c['type']('szkill')
        c['wait_for'](r'Bot finished', 20)
    g, out, ctx = run('immune', v, chain(v, ['e', 'e']), 'e;e',
                      {802: [Mob('A Clone Soldier', 'soldier', immune=True)]}, steps)
    check('immune', ctx['notes'][0] and ctx['notes'][1], 'immune mob: prompt after the first round, no kill by itself')
    check('immune', len(g.cmds('[su')) == 2, 'only one round cast (%d)' % len(g.cmds('[su')))
    check('immune', len(g.cmds('kill soldier')) == 1 and complete(g), 'szkill kills it and the bot finishes')
    return out


def s_copies():
    v = [901, 902, 903]
    g, out, _ = run('copies', v, chain(v, ['e', 'e']), 'e;e',
                    {902: [Mob('A Leago', 'leago', moves_on=1, count=2)]},
                    lambda c: c['wait_for'](r'Bot finished', 25),
                    pre='#var szc_p[prompt] 1;#var szc_hold 1')
    check('copies', len(g.cmds('[su')) == 2 and not g.cmds('kill') and complete(g), 'two copies {2}: both pushed in one round, then the step (prompt and hold left from an old run are reset)')
    return out


ALL = [('push3', s_push3), ('sticky6', s_sticky6), ('skip', s_skip), ('killmark', s_killmark),
       ('names', s_names_deadend), ('persist', s_persist), ('stamina', s_stamina), ('immune', s_immune),
       ('copies', s_copies)]

if __name__ == '__main__':
    want = sys.argv[1:]
    if not want:
        for f in ('szc_data.tin', 'szlearn.log'):
            try:
                os.remove(os.path.join(REPO, 'chars/cable/private', f))
            except OSError:
                pass
    for n, f in ALL:
        if not want or n in want:
            f()
    bad = [r for r in RESULTS if not r[1]]
    print('%d checks, %d failed' % (len(RESULTS), len(bad)))
    sys.exit(1 if bad else 0)
