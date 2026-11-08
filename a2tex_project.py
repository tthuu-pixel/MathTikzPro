"""A2Tex project validation and portable, editable exam documents."""
import base64
import json
import re
from a2tex_tikz import PREAMBLE, PREVIEW_MACROS

FIELDS={'name':'Thầy Tuấn','logo':'Chữ','class_code':'12A1','subject':'Toán','grade':'12','year':'2026–2027','code':'101','title':'ĐỀ KIỂM TRA','time':'90 phút','structure':'','display':'Đề và lời giải'}

def tex_escape(value):
    return ''.join({'\\':r'\textbackslash{}','&':r'\&','%':r'\%','$':r'\$','#':r'\#','_':r'\_','{':r'\{','}':r'\}','~':r'\textasciitilde{}','^':r'\textasciicircum{}'}.get(c,c) for c in value)

def exam_document(body,fields,template='Thầy Tuấn',header=''):
    if r'\documentclass' in body:return body
    f={key:tex_escape(str(fields.get(key,default))) for key,default in FIELDS.items()}
    preamble=PREAMBLE.replace(r'\documentclass[border=5pt,varwidth]{standalone}',r'\documentclass[12pt,a4paper]{article}')+r'\usepackage[margin=2cm]{geometry}'+'\n'+PREVIEW_MACROS
    preamble+='\n'+r'\newcounter{a2question}'
    for env in ('ex','bt','vd'):
        preamble=preamble.replace(r'\newenvironment{'+env+r'}{\par\medskip}{\par}',r'\newenvironment{'+env+r'}{\par\medskip\refstepcounter{a2question}\noindent\textbf{Câu \thea2question. }}{\par}')
    heading=header or (r'\begin{center}\textbf{'+f['name']+r'}\hfill '+f['year']+r'\\[6pt]{\Large\bfseries '+f['title']+r'}\\Môn '+f['subject']+' – Lớp '+f['grade']+r'\qquad Mã đề '+f['code']+r'\\Lớp: '+f['class_code']+r'\qquad Thời gian: '+f['time']+r'\end{center}'+ '\n'+f['structure'])
    if fields.get('logo')=='Không' and not header:heading=heading.replace(r'\textbf{'+f['name']+'}', '')
    # Template names select portable heading styles; no unavailable private class files.
    if not header and template=='TTE':heading=r'\noindent\fbox{\parbox{.95\linewidth}{'+heading+'}}'
    if not header and template=='SL':heading=heading.replace(r'\Large',r'\large')
    if f['display']=='Chỉ đề':
        preamble+='\n'+r'\renewcommand{\loigiai}[1]{}'
    if template=='T&L':
        preamble+='\n'+r'\usepackage{answers}\Newassociation{a2solution}{Solution}{a2ans}'
        preamble+='\n'+r'\renewcommand{\loigiai}[1]{\begin{a2solution}#1\end{a2solution}}'
        body=r'\Opensolutionfile{a2ans}[a2tex-loigiai]'+'\n'+body+'\n'+r'\Closesolutionfile{a2ans}'
        if f['display']!='Chỉ đề':body+='\n'+r'\section*{Lời giải}\input{a2tex-loigiai.tex}'
    return preamble+'\n'+r'\begin{document}'+'\n'+heading+'\n'+body+'\n'+r'\end{document}'

def preview_source(code,cfg):
    cfg=dict(cfg);cfg['_fragment_mode']=True;cfg['_deps']='';cfg['user_preamble']=''
    match=re.search(r'\\begin\{document\}',code)
    if match:
        cfg['full_preamble']=code[:match.start()]
        return code[match.end():].rsplit(r'\end{document}',1)[0],cfg
    cfg['full_preamble']=PREAMBLE+PREVIEW_MACROS
    if r'\begin{tikzpicture}' not in code and re.match(r'\s*\\(?:draw|path|fill|shade|node|coordinate|tikzset|foreach|clip)\b',code):code='\\begin{tikzpicture}\n'+code+'\n\\end{tikzpicture}'
    return code,cfg

def validate_project(data):
    if not isinstance(data,dict) or data.get('format')!='a2tex-project' or data.get('version')!=1:raise ValueError('Không đúng định dạng dự án A2Tex-Pro phiên bản 1.')
    for key in ('latex','tikz','exam','header','ts_input','names_output'):
        if not isinstance(data.get(key,''),str) or len(data.get(key,''))>10_000_000:raise ValueError('Nội dung dự án không hợp lệ: '+key)
    for group in ('exam_files','ts_files','name_files'):
        rows=data.get(group,[])
        if not isinstance(rows,list) or len(rows)>1000:raise ValueError('Danh sách tệp quá lớn.')
        for row in rows:
            if not isinstance(row,dict) or not isinstance(row.get('name'),str) or not isinstance(row.get('text',''),str):raise ValueError('Dữ liệu tệp không hợp lệ.')
    for key in ('outputs','ts_results'):
        values=data.get(key,{})
        if not isinstance(values,dict) or not all(isinstance(k,str) and isinstance(v,str) for k,v in values.items()):raise ValueError('Kết quả trong dự án không hợp lệ.')
    for key in ('reference','names_reference'):
        value=data.get(key,'')
        if not isinstance(value,str) or len(value)>15_000_000:raise ValueError('Ảnh dự án không hợp lệ.')
        if value:base64.b64decode(value,validate=True)
    settings=data.get('settings',{})
    if not isinstance(settings,dict):raise ValueError('Cấu hình không hợp lệ.')
    if any(key.lower() in ('api_key','apikey','providers','keys','token') for key in settings):raise ValueError('Dự án không được chứa khóa API.')
    return data
