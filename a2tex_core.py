"""Local, selection-safe A2Tex transformations and non-destructive batch exports."""
import csv
from dataclasses import dataclass
import io
import json
from pathlib import Path
import re
import unicodedata
import zipfile
from app_core import mask_tex_comments
from tex_dependencies import group_end


@dataclass(frozen=True)
class Block:
    start:int
    end:int
    env:str
    raw:str


def environments(text,names=None):
    masked=mask_tex_comments(text);stack=[];out=[]
    for match in re.finditer(r'\\(begin|end)\{([^}]+)\}',masked):
        name=match[2]
        if match[1]=='begin':stack.append((name,match.start()))
        elif stack and stack[-1][0]==name:
            _,start=stack.pop()
            if names is None or name in names:
                out.append(Block(start,match.end(),name,text[start:match.end()]))
    return sorted(out,key=lambda block:(block.start,-block.end))


def questions(text):
    out=[];end=-1
    for block in environments(text,{'ex','bt','vd'}):
        if block.start>=end:out.append(block);end=block.end
    return out


def command_groups(text,name,count=1):
    masked=mask_tex_comments(text)
    for match in re.finditer(r'\\'+re.escape(name)+r'(?![a-zA-Z@])',masked):
        pos=match.end();args=[];option=''
        while pos<len(text) and masked[pos].isspace():pos+=1
        if pos<len(text) and masked[pos]=='[':
            end=group_end(masked,pos,'[',']')
            if end is None:continue
            option=text[pos:end];pos=end
        for _ in range(count):
            while pos<len(text) and masked[pos].isspace():pos+=1
            if pos>=len(text) or masked[pos]!='{':break
            end=group_end(masked,pos)
            if end is None:break
            args.append(text[pos+1:end-1]);pos=end
        if len(args)==count:yield match.start(),pos,option,args


def outside_figures(text,fn):
    blocks=environments(text,{'tikzpicture'})
    blocks += [Block(m.start(),m.end(),'literal',m[0]) for m in re.finditer(r'\\begin\{(verbatim\*?|lstlisting|minted|comment)\}.*?\\end\{\1\}',text,re.S)]
    blocks += [Block(m.start(),m.end(),'literal',m[0]) for m in re.finditer(r'\\verb\*?([^A-Za-z\s]).*?\1',text)]
    masked=mask_tex_comments(text)
    blocks += [Block(m.start(),m.end(),'comment',m[0]) for m in re.finditer(r'%[^\n]*',text) if masked[m.start()]==' ']
    blocks.sort(key=lambda b:(b.start,-b.end))
    out=[];pos=0
    for block in blocks:
        if block.start<pos:continue
        out.extend((fn(text[pos:block.start]),block.raw));pos=block.end
    out.append(fn(text[pos:]));return ''.join(out)


def math_spans(text):
    masked=mask_tex_comments(text);opener=None;start=0;out=[]
    token=re.compile(r'\\\[|\\\]|\\\(|\\\)|\\.|\$\$|\$')
    pairs={r'\[':r'\]',r'\(':r'\)','$':'$','$$':'$$'}
    for match in token.finditer(masked):
        value=match[0]
        if opener is None and value in pairs:opener=value;start=match.start()
        elif opener and value==pairs[opener]:
            out.append((start,match.end(),opener,pairs[opener]));opener=None
    return out


def protect_text(body,fn):
    ranges=[]
    for name in ('text','mbox','operatorname'):
        ranges.extend((a,b) for a,b,_,_ in command_groups(body,name))
    ranges.sort();out=[];pos=0
    for a,b in ranges:
        if a<pos:continue
        out.extend((fn(body[pos:a]),body[a:b]));pos=b
    out.append(fn(body[pos:]));return ''.join(out)


def math_map(text,fn,with_delimiters=False):
    def process(fragment):
        out=[];pos=0
        for start,end,left,right in math_spans(fragment):
            out.append(fragment[pos:start]);body=fragment[start+len(left):end-len(right)]
            out.append(fn(body,left,right) if with_delimiters else left+protect_text(body,fn)+right);pos=end
        out.append(fragment[pos:]);return ''.join(out)
    return outside_figures(text,process)


def remove_comments(text):
    masked=mask_tex_comments(text);out=[]
    for raw,visible in zip(text.splitlines(keepends=True),masked.splitlines(keepends=True)):
        index=next((i for i,c in enumerate(raw) if c=='%' and i<len(visible) and visible[i]==' '),-1)
        if index<0:out.append(raw);continue
        comment=raw[index:].rstrip('\r\n')
        preserve=bool(re.match(r'%{2,}\s*[=\-]|%\s*-+\s*PHẦN',comment,re.I))
        prefix=raw[:index]
        if re.search(r'\\begin\{(?:ex|bt|vd)\}\s*$',prefix) and re.match(r'%\s*\[[^\]]+\]',comment):preserve=True
        # Literal/verbatim percent signs remain visible to the masker as spaces;
        # restore complete verbatim regions below instead of treating them as comments.
        out.append(raw if preserve else (prefix+'%' if prefix.strip() else '')+('\n' if raw.endswith('\n') else ''))
    result=''.join(out)
    # Process normal ranges only: verbatim/inline verb are handled independently.
    return result


def clean_comments(text):
    literals={}
    def hide(m):
        key='A2TEXLITERAL'+str(len(literals))+'TOKEN';literals[key]=m[0];return key
    text=re.sub(r'\\verb\*?([^A-Za-z\s]).*?\1',hide,text)
    spans=[Block(m.start(),m.end(),'literal',m[0]) for m in re.finditer(r'\\begin\{(verbatim\*?|lstlisting|minted|comment)\}.*?\\end\{\1\}',text,re.S)]
    out=[];pos=0
    for block in spans:
        if block.start<pos:continue
        out.extend((remove_comments(text[pos:block.start]),block.raw));pos=block.end
    out.append(remove_comments(text[pos:]));result=''.join(out)
    for key,value in literals.items():result=result.replace(key,value)
    return result


def question_metadata(text,remove_id=False):
    pattern=re.compile(r'(\\begin\{(?:ex|bt|vd)\})[^\S\n]*(?:%[^\n]*)?')
    def replace(match):
        identifier=re.search(r'%\s*(\[[^\]\n]+\])',match[0])
        return match[1]+(('%'+identifier[1]) if identifier and not remove_id else '')
    return outside_figures(text,lambda value:pattern.sub(replace,value))


def format_code(text):
    # Indentation changes only; never split a comment, formula, command or group.
    literals={}
    def hide_literal(m):
        key='A2TEXFORMATLITERAL'+str(len(literals));literals[key]=m[0];return key
    text=re.sub(r'\\begin\{(verbatim\*?|lstlisting|minted)\}.*?\\end\{\1\}',hide_literal,text,flags=re.S)
    result=[];depth=0;blank=False
    masked=mask_tex_comments(text)
    for raw,line in zip(text.splitlines(),masked.splitlines()):
        stripped=raw.strip()
        if not stripped:
            if not blank:result.append('')
            blank=True;continue
        blank=False
        closing=1 if line.lstrip().startswith((r'\end','}')) else 0
        result.append('    '*max(0,depth-min(closing,depth))+stripped)
        opens=len(re.findall(r'\\begin\{',line))+len(re.findall(r'(?<!\\)\{',re.sub(r'\\(?:begin|end)\{[^}]*\}','',line)))
        closes=len(re.findall(r'\\end\{',line))+len(re.findall(r'(?<!\\)\}',re.sub(r'\\(?:begin|end)\{[^}]*\}','',line)))
        depth=max(0,depth+opens-closes)
    value='\n'.join(result).strip()
    for key,literal in literals.items():value=value.replace(key,literal)
    return value


def remove_blank_lines(text,add_break=False):
    out=[]
    for line in text.splitlines():
        if line.strip():out.append(line.rstrip());continue
        if add_break and out and not out[-1].endswith(('\\\\','{','}')) and not out[-1].lstrip().startswith(('%',r'\begin',r'\end')):
            out[-1]+=r'\\'
    return '\n'.join(out)


def wrap(text,environment):
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9*_-]*',environment):raise ValueError('Tên môi trường không hợp lệ.')
    return '\\begin{'+environment+'}\n'+text.strip()+'\n\\end{'+environment+'}'


def convert_environment(text,environment):
    blocks=questions(text)
    if not blocks:
        all_blocks=environments(text)
        if all_blocks and all_blocks[0].raw.strip()==text.strip():blocks=[all_blocks[0]]
        else:return wrap(text,environment)
    for block in reversed(blocks):
        body=block.raw[len('\\begin{'+block.env+'}'):-len('\\end{'+block.env+'}')]
        text=text[:block.start]+'\\begin{'+environment+'}'+body+'\\end{'+environment+'}'+text[block.end:]
    return text


def question_type(raw):
    masked=mask_tex_comments(raw)
    if re.search(r'\\choiceTF\b',masked):return 'TF'
    if re.search(r'\\choice\b',masked):return 'TN'
    if re.search(r'\\shortans\b',masked):return 'TLN'
    return 'TL'


def convert_question(text,kind):
    environment=kind if kind in ('bt','vd') else 'ex'
    if not questions(text):return text_questions(text,kind)
    result=convert_environment(text,environment)
    if kind in ('TN','TF'):
        result=re.sub(r'\\choice(?:TF)?\b',lambda _:r'\choiceTF' if kind=='TF' else r'\choice',result)
        if kind=='TF':
            for start,end,_,args in reversed(list(command_groups(result,'loigiai'))):
                solution=args[0].replace(r'\begin{enumerate}',r'\begin{itemchoice}').replace(r'\end{enumerate}',r'\end{itemchoice}').replace(r'\begin{itemize}',r'\begin{itemchoice}').replace(r'\end{itemize}',r'\end{itemchoice}')
                solution=re.sub(r'\\item\b',lambda _:r'\itemch',solution)
                result=result[:start]+r'\loigiai{'+solution+'}'+result[end:]
    if kind=='TLN':
        for block in reversed(questions(result)):
            raw=block.raw
            if question_type(raw)=='TLN':continue
            for command in ('choiceTF','choice'):
                for start,end,_,_ in reversed(list(command_groups(raw,command,4))):
                    raw=raw[:start]+'\n'+'\n'.join('% '+line for line in raw[start:end].splitlines())+'\n'+raw[end:]
            position=raw.find(r'\loigiai')
            if position<0:position=raw.rfind(r'\end{')
            raw=raw[:position]+r'\shortans[0]{$ $}'+'\n'+raw[position:]
            result=result[:block.start]+raw+result[block.end:]
    return result


def text_questions(text,kind='Auto'):
    if questions(text):return text if kind=='Auto' else convert_question(text,kind)
    starts=list(re.finditer(r'(?im)^\s*(Câu|Bài|Ví dụ)\s*\d+[.:)]?\s*',text))
    chunks=[]
    if starts:
        prefix=text[:starts[0].start()]
        for i,start in enumerate(starts):chunks.append((start[1],text[start.end():starts[i+1].start() if i+1<len(starts) else len(text)]))
    else:prefix='';chunks=[('Câu',text)]
    out=[prefix.rstrip()] if prefix.strip() else []
    for heading,body in chunks:
        solution=re.split(r'(?im)^\s*(?:Lời giải|Hướng dẫn giải)\s*[:.]\s*',body,maxsplit=1)
        body=solution[0].strip();answer=solution[1].strip() if len(solution)>1 else ''
        selected=kind
        if kind=='Auto':
            selected='vd' if heading.lower()=='ví dụ' else ('bt' if heading.lower()=='bài' else ('TF' if re.search(r'(?m)^\s*a\)',body) else ('TN' if re.search(r'(?:^|\s)A[.)]\s',body) else 'TL')))
        env=selected if selected in ('bt','vd') else 'ex'
        options=''
        if selected in ('TN','TF'):
            letters='ABCD' if selected=='TN' else 'abcd'
            markers=list(re.finditer(r'(?m)(?:^|[ \t]{2,}|\n)\s*(['+letters+r'])[.)]\s+',body))
            if [m[1] for m in markers]!=list(letters):
                raise ValueError('Cần đủ bốn phương án '+', '.join(letters)+'. Nội dung gốc chưa bị thay đổi.')
            choices=[body[m.end():markers[i+1].start() if i+1<4 else len(body)].strip() for i,m in enumerate(markers)]
            body=body[:markers[0].start()].rstrip()
            options='\n'+('\\choiceTF' if selected=='TF' else '\\choice')+'\n'+'\n'.join('{'+c+'}' for c in choices)
        elif selected=='TLN':options='\n'+r'\shortans[0]{$ $}'
        content=body+options+'\n'+r'\loigiai{'+answer+'}'
        if selected=='TF':
            content=re.sub(r'\\item\b',lambda _:r'\itemch',content.replace(r'\begin{enumerate}',r'\begin{itemchoice}').replace(r'\end{enumerate}',r'\end{itemchoice}').replace(r'\begin{itemize}',r'\begin{itemchoice}').replace(r'\end{itemize}',r'\end{itemchoice}'))
        out.append(wrap(content,env))
    return '\n'.join(out)


def convert_list(text,kind='enumerate',columns=1,style='a, b, c',convert=False):
    labels={'a, b, c':r'\alph*)','A, B, C':r'\Alph*)','1, 2, 3':r'\arabic*)','i, ii, iii':r'\roman*)','B1, B2, B3':r'B\arabic*.','C1, C2, C3':r'C\arabic*.'}
    blocks=environments(text,{'enumerate','itemize','listEX','itemchoice','multicols'})
    if convert and blocks:
        # Preserve every item body and nested list, changing only the outer list.
        block=next((b for b in blocks if b.env!='multicols'),blocks[0])
        opening=re.match(r'\\begin\{[^}]+\}(?:\[[^\]]*\])?(?:\{\d+\})?',block.raw)
        body=block.raw[opening.end():block.raw.rfind(r'\end{')]
        body=re.sub(r'\\(?:itemch|item)\b',lambda _:r'\itemch' if kind=='itemchoice' else r'\item',body)
        formatted=body.strip()
    else:
        lines=[re.sub(r'^\s*(?:[-•]|[a-dA-D\d]+[.)]|(?:Bước|Cách)\s*\d+[:.)]?)\s*','',line).strip() for line in text.splitlines() if line.strip()]
        formatted='\n'.join((r'\itemch ' if kind=='itemchoice' else r'\item ')+line for line in lines)
        block=None
    if kind=='listEX':opening=r'\begin{listEX}['+str(columns)+']'
    elif kind=='enumerate':opening=r'\begin{enumerate}[label='+labels.get(style,labels['a, b, c'])+']'
    else:opening='\\begin{'+kind+'}'
    result=opening+'\n'+formatted+'\n\\end{'+kind+'}'
    if columns>1 and kind!='listEX':result=r'\begin{multicols}{'+str(columns)+'}\n'+result+'\n'+r'\end{multicols}'
    return text[:block.start]+result+text[block.end:] if block else result


def immini(text,remove=False):
    if remove:
        for start,end,_,args in reversed(list(command_groups(text,'immini',2))):
            text=text[:start]+args[0].strip()+'\n'+wrap(args[1],'center')+text[end:]
        return text
    def one(value):
        images=environments(value,{'tikzpicture'})
        spans=[(b.start,b.end,b.raw) for b in images]
        for m in re.finditer(r'\\includegraphics(?:\[[^]]*\])?\{[^}]*\}',mask_tex_comments(value)):spans.append((m.start(),m.end(),value[m.start():m.end()]))
        if not spans:return value
        start,end,image=sorted(spans)[0]
        return '\\immini{\n'+(value[:start]+value[end:]).strip()+'\n}{\n'+image+'\n}'
    blocks=questions(text)
    if not blocks:return one(text)
    for block in reversed(blocks):
        left='\\begin{'+block.env+'}';right='\\end{'+block.env+'}'
        body=block.raw[len(left):-len(right)]
        # Keep the solution macro outside an immini argument.
        marker=body.find(r'\loigiai')
        if marker>=0:body=one(body[:marker])+'\n'+body[marker:]
        else:body=one(body)
        text=text[:block.start]+left+'\n'+body+'\n'+right+text[block.end:]
    return text


SYMBOLS={'×':r'\times ','·':r'\cdot ','≤':r'\le ','≥':r'\ge ','≠':r'\ne ','∞':r'\infty ','π':r'\pi ','α':r'\alpha ','β':r'\beta ','Δ':r'\Delta ','∈':r'\in ','⊥':r'\perp ','∥':r'\parallel '}


def unicode_math(value):
    value=re.sub(r'³√\s*(\([^)]*\)|[A-Za-z0-9]+)',lambda m:r'\sqrt[3]{'+m[1].strip('()')+'}',value)
    for old,new in SYMBOLS.items():value=value.replace(old,new)
    for old,new in {'²':'^{2}','³':'^{3}','ⁿ':'^{n}','₁':'_{1}','₂':'_{2}','₀':'_{0}','₃':'_{3}'}.items():value=value.replace(old,new)
    value=re.sub(r'³?√\s*(\([^)]*\)|[A-Za-z0-9]+)',lambda m:r'\sqrt'+('[3]' if m[0].startswith('³') else '')+'{'+m[1].strip('()')+'}',value)
    value=re.sub(r'(?<![\\\w])([A-Za-z0-9]+)\s*/\s*([A-Za-z0-9]+)(?!\w)',lambda m:r'\frac{'+m[1]+'}{'+m[2]+'}',value)
    value=re.sub(r'(?<![\\\w])(sin|cos|tan|cot|log|ln)(?!\w)',lambda m:'\\'+m[1],value)
    return value.strip()


def insert_math(text):
    def one(value):
        spans=math_spans(value);out=[];pos=0
        def plain(fragment):
            pattern=r'(?<![\w\\])(?:[A-Za-z0-9]+(?:[²³ⁿ₀₁₂₃]|\^\{?\d+\}?)?|[√πΔαβ∞])(?:\s*(?:[=+*/×·≤≥≠∈⊥∥−-])\s*(?:[A-Za-z0-9]+[²³ⁿ₀₁₂₃]?|[√πΔαβ∞]))+(?!\w)|(?<![\w\\])[A-Za-z][²³ⁿ₀₁₂₃]|[πΔαβ∞]|³?√\s*(?:\([^)]*\)|[A-Za-z0-9]+)'
            return ''.join(line if line.lstrip().startswith('%') else re.sub(pattern,lambda m:'$'+unicode_math(m[0])+'$',line) for line in fragment.splitlines(keepends=True))
        for start,end,_,_ in spans:out.extend((plain(value[pos:start]),value[start:end]));pos=end
        out.append(plain(value[pos:]));return ''.join(out)
    return outside_figures(text,one)


def brackets(value):
    pairs=[];stack=[]
    for match in re.finditer(r'\\.|[()[\]]',value):
        char=match[0]
        if char in ('(','['):stack.append((char,match.start()))
        elif stack and char==(')' if stack[-1][0]=='(' else ']'):
            opening,start=stack.pop()
            if re.search(r'\\(?:d?frac|sqrt|int|sum|prod|lim|bigcup|bigcap)\b',value[start:match.start()]) and not value[max(0,start-5):start].endswith(r'\left'):
                pairs.extend(((start,r'\left'),(match.start(),r'\right')))
    for pos,token in sorted(pairs,reverse=True):value=value[:pos]+token+value[pos:]
    return value


def formula(text,operation):
    if operation=='B1':return insert_math(text)
    if operation=='B10':return math_map(text,lambda b,l,r:(r'\['+b+r'\]') if l=='$$' else l+b+r,True)
    if operation=='B0':
        for code in ('B1','B2','B3','B12','B4','B6','B7','B8','B10','B11'):text=formula(text,code)
        return text
    if operation=='B8':
        def punctuate(value):
            lines=[]
            for line in value.splitlines():
                stripped=line.rstrip()
                if stripped and not stripped.lstrip().startswith(('\\','%')) and not stripped.endswith(('.',':',';','!','?','{','}','\\')):stripped+='.'
                lines.append(stripped)
            return '\n'.join(lines)
        return outside_figures(text,punctuate)
    if operation in ('B13','B14'):
        macro='heva' if operation=='B13' else 'hoac'
        for block in reversed(environments(text,{'cases','aligned'} if macro=='heva' else {'aligned'})):
            prefix=text[max(0,block.start-8):block.start]
            if block.env=='aligned' and not prefix.endswith(r'\left\{' if macro=='heva' else r'\left['):continue
            body=block.raw[block.raw.find('}')+1:block.raw.rfind(r'\end{')].strip()
            body=re.sub(r'(?<!\\)&','',body);rows=re.split(r'\\\\',body)
            replacement='\\'+macro+'{'+r'\\'.join('&'+row.strip() for row in rows if row.strip())+'}'
            start=block.start;prefix=text[max(0,start-8):start]
            if prefix.endswith(r'\left\{') or prefix.endswith(r'\left['):start-=7 if prefix.endswith(r'\left\{') else 6
            end=block.end
            if text[end:].startswith(r'\right.'):end+=7
            text=text[:start]+replacement+text[end:]
        connector=' và ' if macro=='heva' else ' hoặc '
        if connector in text and not environments(text) and '\n' not in text:
            text='\\'+macro+'{'+r'\\'.join('&'+piece.strip() for piece in text.split(connector))+'}'
        return text
    def transform(value):
        if operation=='B2':return re.sub(r'[ \t]+',' ',value).strip()
        if operation=='B3':
            return value
        if operation in ('B4','B5'):
            token=r'\cdot' if operation=='B4' else r'\times'
            value=re.sub(r'\\(?:times|cdot)\b',lambda _:token,value)
            return re.sub(r'(?<=[A-Za-z}\)])\s*\.\s*(?=[A-Za-z\\({])',lambda _:' '+token+' ',value)
        if operation=='B6':return re.sub(r'(?<=\d),(?=\d)',lambda _:r'{,}',value)
        if operation=='B9':return re.sub(r'(?<![\w\\])(\d{1,3})\^(?:\{0\}|0)(?!\d)',lambda m:m[1]+r'^\circ',value)
        if operation=='B11':return brackets(value)
        if operation=='B12':return re.sub(r'(?<![\d.])\d{1,3}(?:\.\d{3})+(?![\d.])',lambda m:m[0].replace('.',r'\,'),value)
        return value
    if operation=='B3':
        return math_map(text,lambda b,l,r:(', '.join('$'+v.strip()+'$' for v in b.split(','))) if re.fullmatch(r'\s*[A-Z](?:\s*,\s*[A-Z])+\s*',b) else l+b+r,True)
    if operation=='B7':
        def punctuation(body,left,right):
            match=re.search(r'\s*([.,;]+)\s*$',body)
            return left+body[:match.start()].rstrip()+right+match[1][-1] if match else left+body+right
        return outside_figures(math_map(text,punctuation,True),lambda s:re.sub(r'(\$|\\\]|\\\))([.,;])\2+',r'\1\2',s))
    return math_map(text,transform)


def equations(text,operation):
    if operation in ('D1','D2','D3'):
        def delimit(body,left,right):
            if operation=='D1':return (r'\['+body+r'\]') if left=='$$' else ('$$'+body+'$$' if left==r'\[' else left+body+right)
            if operation=='D2':return '$'+body+'$'
            return '$$'+body+'$$' if left=='$' else left+body+right
        return math_map(text,delimit,True)
    if operation in ('D4','D5'):
        def chain(body,left,right):
            depth=0;parts=[];start=0
            for i,char in enumerate(body):
                if char=='{':depth+=1
                elif char=='}':depth-=1
                elif char=='=' and depth==0:parts.append(body[start:i].strip());start=i+1
            if len(parts)<2:return left+body+right
            parts.append(body[start:].strip());rows=[parts[0]+(' &=& ' if operation=='D4' else ' &= ')+parts[1]]
            rows.extend((' &=& ' if operation=='D4' else ' &= ')+part for part in parts[2:])
            body=(' \\\\\n').join(rows)
            return wrap(body,'eqnarray*') if operation=='D4' else '$'+r'\begin{aligned}[t]'+'\n'+body+'\n'+r'\end{aligned}'+'$'
        return math_map(text,chain,True)
    source='eqnarray*' if operation in ('D6','D8') else 'aligned'
    for block in reversed(environments(text,{source})):
        opening=re.match(r'\\begin\{[^}]+\}(?:\[[^\]]*\])?',block.raw)
        body=block.raw[opening.end():block.raw.rfind(r'\end{')]
        if operation in ('D6','D7'):
            body=body.replace('&=&','=').replace('&=','=');body=re.sub(r'\\\\\s*=?\s*',' = ',body)
            replacement='$$'+re.sub(r'\s+',' ',body).strip()+'$$'
        elif operation=='D8':replacement='$'+wrap(body.replace('&=&','&='),'aligned')+'$'
        else:replacement=wrap(body.replace('&=','&=&'),'eqnarray*')
        start,end=block.start,block.end
        for a,b,left,right in math_spans(text):
            if a<=start and end<=b and not text[a+len(left):start].strip() and not text[end:b-len(right)].strip():
                start,end=a,b;break
        text=text[:start]+replacement+text[end:]
    return text


def apply_tool(text,code,**options):
    if code=='format':return format_code(text)
    if code=='bold':return r'\textbf{'+text+'}'
    if code=='italic':return r'\textit{'+text+'}'
    if code=='center':return wrap(text,'center')
    if code=='blank':return remove_blank_lines(text,options.get('add_break',False))
    if code=='comments':return clean_comments(text)
    if code=='metadata':return question_metadata(text,options.get('remove_id',False))
    if code.startswith('B'):return formula(text,code)
    if code.startswith('D'):return equations(text,code)
    if code=='A13':return outside_figures(text,lambda s:re.sub(r'"([^"\n]+)"',lambda m:r'\lq\lq '+m[1]+r'\rq\rq',s))
    raw={'A1':'Auto','A2':'TN','A3':'TF','A4':'TLN','A5':'TL','A6':'bt','A7':'vd'}
    if code in raw:return text_questions(text,raw[code])
    converted={'A8':'TN','A9':'TF','A10':'TLN','A11':'bt','A12':'vd'}
    if code in converted:return convert_question(text,converted[code])
    if code=='A14':return convert_environment(text,options.get('environment','note'))
    if code in ('C9','C10'):return immini(text,code=='C10')
    lists={'C2':'itemize','C3':'enumerate','C4':'listEX','C5':'itemize','C6':'enumerate','C7':'listEX','C8':'itemchoice'}
    if code=='C1':lists[code]='itemize' if re.match(r'\s*[-•]',text) else 'enumerate'
    if code in lists:return convert_list(text,lists[code],int(options.get('columns',1)),options.get('style','a, b, c'),code in ('C5','C6','C7','C8'))
    raise ValueError('Công cụ chưa được nhận diện: '+code)


SECTIONS={'TN':('PHẦN TRẮC NGHIỆM',r'\chtn'),'TF':('PHẦN ĐÚNG SAI',r'\chtf'),'TLN':('PHẦN TRẢ LỜI NGẮN',r'\chtln'),'TL':('PHẦN TỰ LUẬN',r'\chtl')}
PRESETS={'Auto':None,'TN-ĐS-TLN-TL':(12,4,6,2),'TN-ĐS-TLN':(12,4,6,0),'TN-ĐS-TL':(12,4,0,10),'TN-ĐS':(12,4,0,0),'TN-TLN':(12,0,6,0),'TN-TL':(12,0,0,2),'TL':(0,0,0,5)}


def exam_counts(text):
    counts=dict.fromkeys(SECTIONS,0)
    for block in questions(text):counts[question_type(block.raw)]+=1
    return counts


def normalize_exam(text,short_option='0',essay_env='ex',short_to_essay=False):
    blocks=questions(text)
    if not blocks:raise ValueError('Chưa tìm thấy môi trường ex, bt hoặc vd.')
    grouped={key:[] for key in SECTIONS};pos=blocks[0].start
    prefix=text[:pos];suffix=text[blocks[-1].end:]
    for block in blocks:
        between=text[pos:block.start];raw=block.raw;kind=question_type(raw)
        if kind=='TLN':
            if short_to_essay:
                for start,end,_,_ in reversed(list(command_groups(raw,'shortans'))):raw=raw[:start]+'\n'+'\n'.join('% '+line for line in raw[start:end].splitlines())+'\n'+raw[end:]
                kind='TL'
            else:
                raw=re.sub(r'\\shortans(?:\[[^\]]*\])?',lambda _:r'\shortans['+short_option+']',raw)
        if kind=='TL':raw=convert_environment(raw,essay_env)
        grouped[kind].append(between+raw);pos=block.end
    out=[prefix.rstrip()];number=0
    for kind,(title,macro) in SECTIONS.items():
        if not grouped[kind]:continue
        out.extend(('%---'+title+'---',macro))
        for raw in grouped[kind]:number+=1;out.append('%%%=============Câu_'+str(number)+'=============%%%\n'+raw.strip())
    out.append(suffix.lstrip());return '\n'.join(piece for piece in out if piece)


def extract_ts10(files,number,environment='bt',merged=True):
    if not 1<=number<=99:raise ValueError('Thứ tự câu phải từ 1 đến 99.')
    result={};out=[];missing=[]
    for name,text in files:
        blocks=questions(text)
        if not blocks:
            try:blocks=questions(text_questions(text))
            except ValueError:blocks=[]
        if len(blocks)<number:missing.append(name);continue
        raw=convert_environment(blocks[number-1].raw,environment)
        label=Path(name).stem.replace(']','').replace('\n',' ')
        raw=raw.replace('\\begin{'+environment+'}','\\begin{'+environment+'}%['+label+']',1)
        out.append('%%%=============Câu_'+str(len(out)+1)+'=============%%%\n'+raw)
        result[unique_name(safe_name(Path(name).stem)+'-PhatTrienCau'+str(number)+'.tex',result)]=raw
    if merged:result={'9KT25-TS10-HCM-PhatTrienCau'+str(number)+'.tex':'\n'.join(out)} if out else {}
    return result,missing


def safe_name(name):
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',str(name)).strip(' .') or 'TaiLieu'
    if re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?',name):name='_'+name
    return name[:180]


def unique_name(name,used):
    stem,suffix=Path(name).stem,Path(name).suffix;candidate=name;index=1
    lowered={str(value).casefold() for value in used}
    while candidate.casefold() in lowered:candidate=stem+'-Lan'+str(index)+suffix;index+=1
    return candidate


def ascii_name(text):
    value=unicodedata.normalize('NFD',text.replace('đ','d').replace('Đ','D'))
    return ''.join(char for char in value if unicodedata.category(char)!='Mn')


PROVINCES=('Hà Nội|Hải Phòng|Hồ Chí Minh|Đà Nẵng|Cần Thơ|An Giang|Bà Rịa Vũng Tàu|Bắc Giang|Bắc Kạn|Bạc Liêu|Bắc Ninh|Bến Tre|Bình Định|Bình Dương|Bình Phước|Bình Thuận|Cà Mau|Cao Bằng|Đắk Lắk|Đắk Nông|Điện Biên|Đồng Nai|Đồng Tháp|Gia Lai|Hà Giang|Hà Nam|Hà Tĩnh|Hải Dương|Hậu Giang|Hòa Bình|Hưng Yên|Khánh Hòa|Kiên Giang|Kon Tum|Lai Châu|Lâm Đồng|Lạng Sơn|Lào Cai|Long An|Nam Định|Nghệ An|Ninh Bình|Ninh Thuận|Phú Thọ|Phú Yên|Quảng Bình|Quảng Nam|Quảng Ngãi|Quảng Ninh|Quảng Trị|Sóc Trăng|Sơn La|Tây Ninh|Thái Bình|Thái Nguyên|Thanh Hóa|Thừa Thiên Huế|Tiền Giang|Trà Vinh|Tuyên Quang|Vĩnh Long|Vĩnh Phúc|Yên Bái').split('|')


def rename_suffix(name,text,mode,index):
    if mode=='Đánh STT':return str(index).zfill(2)
    context=ascii_name(name+' '+text[:5000]).lower();compact=re.sub(r'[^a-z0-9]','',context)
    province=next((p for p in PROVINCES if re.sub(r'[^a-z0-9]','',ascii_name(p).lower()) in compact),'')
    if not province and 'tphcm' in compact:province='Hồ Chí Minh'
    school=re.search(r'(?im)(?:THPT|THCS|Trường)\s*[:\-]?\s*([^\n\\{}]{3,65})',name+'\n'+text[:5000])
    school_name=re.sub(r'[^A-Za-z0-9]','',ascii_name(school[1])) if school else ''
    province_name=('TP' if province=='Hồ Chí Minh' else '')+''.join(word.title() for word in ascii_name(province).split())
    if mode=='Tên Trường':return school_name or str(index).zfill(2)
    if mode=='Tên Tỉnh-Trường':return '-'.join(v for v in (province_name,school_name) if v) or str(index).zfill(2)
    return province_name or str(index).zfill(2)


def renamed_files(files,prefix,extension=None):
    result={}
    for index,(name,data) in enumerate(files,1):
        suffix=extension if extension is not None else Path(name).suffix
        if suffix and not suffix.startswith('.'):suffix='.'+suffix
        target=unique_name(safe_name(prefix)+'-'+str(index).zfill(2)+(suffix or ''),result)
        result[target]=data
    return result


def zip_files(files):
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as archive:
        for name,content in files.items():archive.writestr(safe_name(name),content)
    return buffer.getvalue()


def filenames_csv(names):
    buffer=io.StringIO(newline='');writer=csv.writer(buffer);writer.writerow(['Tên file'])
    for name in names:writer.writerow(["'"+name if name.startswith(('=','+','-','@')) else name])
    return buffer.getvalue().encode('utf-8-sig')
