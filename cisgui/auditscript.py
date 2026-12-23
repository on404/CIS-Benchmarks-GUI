"""The audit scripts inside the benchmark text. For many settings the scripts in the benchmarks repo have no test, but the Audit text
of the benchmark holds a script that prints PASS or FAIL. This module takes it out, repairs it and says if it is safe to run.

The text comes from a PDF, which broke long lines. A broken line can turn a test into one that always passes, so a result
counts only when the script ran without printing one error. Everything else stays "To check", with the output to look at."""
import base64
import re

START = re.compile(r'^\s*#!\s*/(?:usr/)?bin/(?:env\s+)?(?:ba)?sh\s*$')
VERDICT = re.compile(r'\*\*\s*(PASS|FAIL)\s*\*\*')
COMMAND = re.compile(r'^\s*[#$] (?=\S)')

# Commands that change something. An audit has to read only, so a script with one of these is never run by itself.
_AT = r'(?:^|[;|&({`]|\$\(|\b(?:then|do|else|sudo|xargs|exec|env)\b(?:\s+-\S+)*)\s*(?:/\S*/)?'
CHANGES = re.compile(
    _AT + r'(?:rm|mv|cp|ln|dd|tee|touch|mkdir|rmdir|truncate|install|chmod|chown|chgrp|chattr|setfacl|useradd|userdel|usermod|groupadd|'
    r'groupdel|groupmod|gpasswd|chpasswd|chage\s+-(?!-?l)|passwd\s+(?!-S|--status)|kill|pkill|killall|reboot|shutdown|halt|poweroff|init|mount\s+-|'
    r'umount|swapoff|mkfs\S*|wipefs|parted|fdisk\s+(?!-l)|grub\S*|update-\S+|pam-auth-update|authselect\s+(?!current|check|list|show)|'
    r'dpkg-reconfigure|dpkg\s+-(?:i|r|P)|rpm\s+-(?:[iUFe])|rpm\s+--(?:import|setperms|setugids)|augenrules(?!\s+--check)|ufw\s+(?!status|show|version)|'
    r'nft\s+(?!list)|sysctl\s+(?:-w|-p|--system|--load|--write)|modprobe\s+(?!-n|-c|--showconfig|--dry-run|--show)|insmod|rmmod|depmod|crontab\s+-r|'
    r'curl|wget|nc|ncat|eval|visudo\s+(?!-c)|sshd(?!\s+-[tTG])|aideinit|aide\s+--(?:init|update))\b'
    r'|' + _AT + r'(?:apt|apt-get|dnf|yum|zypper|snap|flatpak)\s+(?:-\S+\s+)*(?:install|remove|purge|erase|update|upgrade|autoremove|clean|dist-upgrade|patch)\b'
    r'|' + _AT + r'systemctl\s+(?:-\S+\s+)*(?:start|stop|restart|reload|enable|disable|mask|unmask|daemon-reload|set-\S+|kill|isolate|edit|reboot|poweroff)\b'
    r'|' + _AT + r'ip6?tables\s+(?:-\S+\s+\S+\s+)?-[ADIFXPNZ]\b'
    r'|' + _AT + r'auditctl\s+-(?![slv]\b)'
    r'|' + _AT + r'(?:sed|perl)\s+(?:-\S+\s+)*-[a-zA-Z]*i|--in-place|-delete\b|-exec\s+(?:rm|chmod|chown|chgrp|mv|sed)\b|-ok\b'
    r'|(?<![<>&\d=-])\d?>>?\s*(?!&|/dev/(?:null|stderr|stdout)\b|\(|\d+(?:\s|$))[^\s=&>|]', re.M)      # "> 0" compares, or makes a file named 0 in the empty folder it runs in


PATTERN = re.compile(r'\\[a-zA-MO-Z.\[(/|]|\[\^|\)[?*+]|[\w)\]*+?]\||\|[\w(\\]')


def open_quote(text):
    """The quote that is still open at the end of this shell text, or ''"""
    quote, skip = '', False
    for c in text:
        if skip:
            skip = False
        elif c == '\\' and quote != "'":
            skip = True
        elif quote:
            quote = '' if c == quote else quote
        elif c in '\'"':
            quote = c
    return quote


def join(last, text):
    """(joined line, is it certain): put together a line the PDF broke. It breaks at a space, which it drops, or after a hyphen,
    which it keeps. But a long search pattern breaks anywhere, and a pattern with a space too many never matches."""
    glued = last.endswith('-') and not re.search(r'(?:^|\s)--$', last)
    quote = open_quote(last)
    if quote and not glued:
        piece = last[last.rfind(quote):] + text[:text.find(quote) if quote in text else None]
        if PATTERN.search(piece.replace('\\n', '').replace('\\"', '')):
            return last + text, False
    return last + ('' if glued else ' ') + text, True


def unwrap(lines):
    """(lines, is it certain): join the lines the PDF broke. The code in these scripts is indented, so a line that starts at
    the left edge inside the braces is the rest of the line before it."""
    out, depth, certain = [], 0, True
    for line in lines:
        text = line.rstrip()
        if depth > 0 and out and text and not text[0].isspace() and text not in ('}', '{') and not text.startswith('#!') and \
                out[-1].strip() not in ('{', ''):
            out[-1], sure = join(out[-1], text)
            certain = certain and sure
            continue
        if text == '{':
            depth += 1
        elif text == '}':
            depth -= 1
        out.append(text)
    return out, certain


def scripts(text):
    """[(script, is it certain)] in one Audit text, repaired: from the #!/ line to the brace that closes it"""
    out, current = [], None
    for line in (text or '').split('\n'):
        if START.match(line):
            current = [line.strip()]
            out.append(current)
        elif current is not None:
            current.append(line)
            if line.rstrip() == '}':
                current = None
    out = [unwrap(s) for s in out if any(x.strip() == '{' for x in s) and s[-1].rstrip() == '}']
    return [('\n'.join(s), certain) for s, certain in out]


NOTHING = re.compile(r'^(?:Nothing should be returned|No output should be returned|Verify nothing is returned)\.?$')
# Words that say the result depends on something a command cannot know
UNSURE = re.compile(r'\bOR\b|\bAND\b|\beither\b|site policy|local policy|\breview\b|example output|output should|verify (?:the )?output|is returned|'
                    r'are returned|\bif not\b|exception|consult|\bmanual|repeat|for each|\{[A-Z_]+\}|<[a-z][^>]*>', re.I)


def silent_commands(record):
    """The commands of an Audit text where every single one is followed by "Nothing should be returned", or [] when it has
    anything else to look at. What stands between the command and that sentence is the rest of the command."""
    out, prose, current = [], [], None
    if re.search(r'\(Manual\)$', record.get('Title', '')):
        return []
    for line in (record.get('Audit') or '').split('\n'):
        if START.match(line):
            return []
        if COMMAND.match(line):
            if current is not None:
                return []
            current = [COMMAND.sub('', line, count=1)]
        elif NOTHING.match(line.strip()):
            if current is None:
                return []
            text = current[0].rstrip()
            for more in current[1:]:
                text, certain = join(text, more.strip())
                if not certain:
                    return []
            out.append(text)
            current = None
        elif current is not None:
            if not line.strip() or len(current) > 6:
                return []
            current.append(line)
        else:
            prose.append(line)
    if not out or current is not None or UNSURE.search('\n'.join(prose)) or any(CHANGES.search(c) for c in out):
        return []
    # Two mistakes in the benchmark texts, each of which makes a test that always passes: "/s" where "\\s" was meant,
    # and a mount option other than the one in the title
    option = re.search(r'\b(nodev|nosuid|noexec)\b', record.get('Title', ''))
    if any('^/s' in c or option and option.group(1) not in c for c in out):
        return []
    return out


def test_for(record):
    """('verdict', script) or ('silent', script) for a setting the app can test by itself, or ('', '')"""
    script = with_verdict(record)
    if script:
        return 'verdict', script
    found = silent_commands(record)
    if found:
        return 'silent', '#!/usr/bin/env bash\nset -o pipefail\n' + '\n'.join(found)
    return '', ''


def with_verdict(record):
    """The script in this recommendation that says PASS or FAIL itself, or '' when there is none that is safe to run"""
    found = [x for x in scripts(record.get('Audit')) if {'PASS', 'FAIL'} <= set(VERDICT.findall(x[0]))]
    return found[0][0] if len(found) == 1 and found[0][1] and not CHANGES.search(found[0][0]) else ''


def commands(record):
    """The commands of the audit steps as one text, for a person to read, correct and run"""
    out, script = [], None
    for line in (record.get('Audit') or '').split('\n'):
        if START.match(line):
            script = [line.strip()]
        elif script is not None:
            script.append(line)
            if line.rstrip() == '}':
                out.append('\n'.join(unwrap(script)[0][1:]))
                script = None
        elif COMMAND.match(line):
            out.append(COMMAND.sub('', line, count=1))
    if script:
        out.append('\n'.join(script[1:]))
    return '\n\n'.join(out)


def verdict(kind, output, errors, code):
    """('pass' or 'fail' or 'manual', detail) for what one script printed"""
    if kind == 'silent':
        if errors.strip():
            return 'manual', 'A command of the audit steps had an error, so its result does not count: ' + errors.strip().split('\n')[0][:200]
        if output.strip():
            return 'fail', 'Nothing should be returned, but this was:\n' + '\n'.join(output.strip().split('\n')[:8])
        if code not in (0, 1):
            return 'manual', 'A command of the audit steps ended with exit code %s, so its result does not count.' % code
        return 'pass', ''
    found = set(VERDICT.findall(output))
    lines = [x.strip(' -*') for x in output.split('\n')]
    lines = [x for x in lines if x and not re.match(r'(?:Audit Result:?|PASS|FAIL|Reasons? for audit failure.*|Correctly set:?)$', x)]
    text = '\n'.join(lines[:12])
    if errors.strip():
        return 'manual', 'The audit script of the benchmark had an error, so its result does not count: ' + errors.strip().split('\n')[0][:200]
    if re.search(r'\breview\b', output, re.I):
        return 'manual', 'The audit script of the benchmark asks for a look:\n' + text
    if len(found) != 1:
        return 'manual', 'The audit script of the benchmark did not say pass or fail.' + ('\n' + text if text else '')
    return ('pass' if found == {'PASS'} else 'fail'), text


# --- running them ----------------------------------------------------------------------
RUNNER = r"""#!/usr/bin/env bash
# Made by CIS-Benchmarks-GUI: the tests of the benchmark text for settings the scripts have no check for.
# They only read. Each prints one line: @@test NUMBER EXIT-CODE OUTPUT ERRORS, the last two in base64.
export LC_ALL=C
work=$(mktemp -d) || exit 1
trap 'rm -rf "$work"' EXIT
trap 'echo "Stopped before the end."; exit 130' HUP INT TERM
mkdir "$work/empty"
limit=""; command -v timeout > /dev/null 2>&1 && limit="timeout 120"
code() { head -c 20000 "$1" | base64 | tr -d '\n'; }
run() {
    cat > "$work/test"
    ( cd "$work/empty" && exec $limit bash "$work/test" ) < /dev/null > "$work/out" 2> "$work/err"
    echo "@@test $1 $? $(code "$work/out"). $(code "$work/err")."
}
"""


def write_runner(path, tests):
    """tests: [(number, script)]"""
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(RUNNER)
        for number, script in tests:
            f.write("\nrun %s <<'CIS_TEST_END'\n%s\nCIS_TEST_END\n" % (number, script))
        f.write('\necho "%d tests done. Nothing was changed."\n' % len(tests))


TEST_LINE = re.compile(r'^@@test (\S+) (\d+) (\S*)\. (\S*)\.$')


def read_line(line, kinds):
    """(number, result, detail) from one line of the runner. kinds: {number: 'verdict' or 'silent'}"""
    m = TEST_LINE.match(line)
    if not m or m.group(1) not in kinds:
        return None
    output, errors = (base64.b64decode(x).decode('utf-8', 'replace') for x in m.group(3, 4))
    return (m.group(1),) + verdict(kinds[m.group(1)], output, errors, int(m.group(2)))
