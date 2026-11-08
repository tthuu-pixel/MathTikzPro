"""Read complete TeX dependency commands without truncating nested groups."""
import re
from app_core import mask_tex_comments


def group_end(masked, start, opening='{', closing='}'):
    depth=0
    for match in re.finditer(r'\\.|['+re.escape(opening+closing)+']', masked[start:], re.S):
        token=match[0]
        if token==opening:
            depth+=1
        elif token==closing:
            depth-=1
            if depth==0:
                return start+match.end()
    return None


def balanced(text):
    masked=mask_tex_comments(text)
    depth=0
    for match in re.finditer(r'\\.|[{}]', masked, re.S):
        if match[0]=='{':depth+=1
        elif match[0]=='}':depth-=1
        if depth<0:return False
    return depth==0


COMMAND=re.compile(r'\\(?:definecolor|colorlet|usetikzlibrary|usepgfplotslibrary|pgfplotsset|tikzset|tikzstyle|pgfdeclare[a-zA-Z]*|pgfmathdeclarefunction|(?:re)?newcommand|providecommand|def|usepackage)\b')


def dependencies(text):
    """Preserve line breaks, comments, order and arbitrary brace nesting."""
    masked=mask_tex_comments(text)
    found=[]
    cursor=0
    for match in COMMAND.finditer(masked):
        if match.start()<cursor:continue
        pos=match.end()
        command=match[0]
        if command==r'\def':
            header=re.match(r'\s*\\[a-zA-Z@]+[^{}]*',masked[pos:])
            if not header:continue
            pos+=header.end()
        while pos<len(masked) and masked[pos].isspace():pos+=1
        end=pos
        groups=0
        while pos<len(masked):
            if masked[pos] in '{[':
                opening=masked[pos]
                end=group_end(masked,pos,opening,'}' if opening=='{' else ']')
                if end is None:break
                groups+=opening=='{'
                pos=end
                while pos<len(masked) and masked[pos].isspace():pos+=1
            elif command in (r'\newcommand',r'\renewcommand',r'\providecommand') and groups==0 and masked[pos]=='\\':
                name=re.match(r'\\[a-zA-Z@]+',masked[pos:])
                if not name:break
                pos+=name.end();end=pos
            elif command==r'\tikzstyle' and masked[pos]=='=':
                pos+=1
                while pos<len(masked) and masked[pos].isspace():pos+=1
            else:break
        required={r'\definecolor':3,r'\colorlet':2,r'\pgfmathdeclarefunction':3}.get(command,1)
        if end is not None and groups>=required:
            value=text[match.start():end].strip()
            if balanced(value):
                found.append(value);cursor=end
    return '\n'.join(found)


def render_dependencies(text):
    """Recover complete declarations from caches damaged by older importers."""
    return text if balanced(text) else dependencies(text)
