"""TikZ generators: correct centers, editable coordinates and useful recipe groups."""
import re
from app_core import mask_tex_comments

CATEGORIES=['Khai báo TikZ','Hình học phẳng','Hình không gian','Đường tròn và elip','Đồ thị hàm số và BBT','Sơ đồ – biểu đồ','Hình thực tế','Tcolorbox','Tikzset','Kho ảnh thực tế']


def point_names(code):
    pattern=r'\bcoordinate\s*(?:\[[^]]*\])?\s*\(([^)]+)\)|\\coordinate\s*(?:\[[^]]*\])?\s*\(([^)]+)\)'
    return list(dict.fromkeys((m[1] or m[2]).strip() for m in re.finditer(pattern,mask_tex_comments(code))))


def point(value):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_'\-]*",value.strip()):raise ValueError('Tên điểm chỉ dùng chữ, số, dấu gạch dưới hoặc dấu nháy.')
    return value.strip()


def expression(value):
    value=value.strip()
    if not value or any(c in value for c in '{};\\\n'):raise ValueError('Tham số không hợp lệ.')
    return value


def drawing(scale='1',variables='a=3, b=2'):
    declarations=[]
    for piece in re.split(r'[,;]',variables):
        if not piece.strip():continue
        if '=' not in piece:raise ValueError('Khai báo biến theo dạng a=3, b=2.')
        name,value=piece.split('=',1)
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',name.strip()) or name.strip() in ('e','y'):raise ValueError('Tên biến không hợp lệ; tránh e, y.')
        declarations.append(name.strip()+'='+expression(value)+';')
    return '\\begin{tikzpicture}[declare function={'+''.join(declarations)+'},line join=round,line cap=round,>=stealth,font=\\footnotesize,scale='+expression(scale)+']\n\t\n\\end{tikzpicture}'


POINT_FIELDS={
'midpoint':[('A','Đầu mút 1','A'),('B','Đầu mút 2','B'),('P','Trung điểm','M')],
'central':[('A','Điểm gốc','A'),('O','Tâm đối xứng','O'),('P','Điểm ảnh',"A'")],
'axial':[('A','Điểm gốc','A'),('B','Đầu trục 1','B'),('C','Đầu trục 2','C'),('H','Chân chiếu','H'),('P','Điểm đối xứng',"A'")],
'homothety':[('A','Điểm gốc','A'),('O','Tâm vị tự','O'),('k','Tỉ số k','2'),('P','Điểm ảnh',"A'")],
'rotation':[('A','Điểm gốc','A'),('O','Tâm quay','O'),('k','Tỉ số k','1'),('angle','Góc quay','60'),('P','Điểm ảnh',"A'")],
'projection':[('A','Điểm cần chiếu','A'),('B','Đầu đoạn 1','B'),('C','Đầu đoạn 2','C'),('H','Chân chiếu','H')],
'centroid':[('A','Đỉnh A','A'),('B','Đỉnh B','B'),('C','Đỉnh C','C'),('P','Trọng tâm','G'),('M','Trung điểm AB (tùy chọn)',''),('N','Trung điểm BC (tùy chọn)','')],
'orthocenter':[('A','Đỉnh A','A'),('B','Đỉnh B','B'),('C','Đỉnh C','C'),('P','Trực tâm','H'),('H1','Chân đường cao A','H_1'),('H2','Chân đường cao B','H_2'),('H3','Chân đường cao C','H_3')],
'circle':[('O','Tâm','O'),('r','Bán kính','3'),('A','Điểm đã có trên đường tròn (tùy chọn)',''),('angle','Góc quay','45'),('P','Điểm mới','M')],
'ellipse':[('O','Tâm','O'),('a','Bán trục a','3'),('b','Bán trục b','2'),('angle','Góc tham số','45'),('P','Điểm mới','M')],
}
POINT_LABELS={'midpoint':'Trung điểm','central':'Đối xứng tâm','axial':'Đối xứng trục','homothety':'Phép vị tự','rotation':'Phép quay tỉ số k','projection':'Hình chiếu','centroid':'Trọng tâm','orthocenter':'Trực tâm','circle':'Điểm trên đường tròn','ellipse':'Điểm trên elip'}


def point_command(kind,values):
    values=dict(values)
    for key in values:
        if key.startswith('draw_'):continue
        if not values[key].strip():continue
        values[key]=expression(values[key]) if key in ('k','angle','r','a','b') else point(values[key])
    v=values
    if kind=='midpoint':parts=['($('+v['A']+')!0.5!('+v['B']+')$) coordinate ('+v['P']+')']
    elif kind=='central':parts=['($('+v['O']+')!-1!('+v['A']+')$) coordinate ('+v['P']+')']
    elif kind=='axial':parts=['($('+v['B']+')!('+v['A']+')!('+v['C']+')$) coordinate ('+v['H']+')','($('+v['H']+')!-1!('+v['A']+')$) coordinate ('+v['P']+')']
    elif kind=='homothety':parts=['($('+v['O']+')!'+v['k']+'!('+v['A']+')$) coordinate ('+v['P']+')']
    elif kind=='rotation':parts=['($('+v['O']+')!'+v['k']+'!'+v['angle']+':('+v['A']+')$) coordinate ('+v['P']+')']
    elif kind=='projection':parts=['($('+v['B']+')!('+v['A']+')!('+v['C']+')$) coordinate ('+v['H']+')']
    elif kind=='centroid':
        a,b,c=v['A'],v['B'],v['C'];mid,n=v.get('M',''),v.get('N','');parts=[]
        if mid:parts.append('($('+a+')!0.5!('+b+')$) coordinate ('+mid+')')
        if n:parts.append('($('+b+')!0.5!('+c+')$) coordinate ('+n+')')
        if mid and n:parts.append('(intersection of '+c+'--'+mid+' and '+a+'--'+n+') coordinate ('+v['P']+')')
        elif mid:parts.append('($('+c+')!2/3!('+mid+')$) coordinate ('+v['P']+')')
        elif n:parts.append('($('+a+')!2/3!('+n+')$) coordinate ('+v['P']+')')
        else:parts.append('(barycentric cs:'+a+'=1,'+b+'=1,'+c+'=1) coordinate ('+v['P']+')')
    elif kind=='orthocenter':
        a,b,c=v['A'],v['B'],v['C'];h1,h2,h3=v['H1'],v['H2'],v['H3']
        parts=['($('+b+')!('+a+')!('+c+')$) coordinate ('+h1+')','($('+a+')!('+b+')!('+c+')$) coordinate ('+h2+')','($('+a+')!('+c+')!('+b+')$) coordinate ('+h3+')','(intersection of '+a+'--'+h1+' and '+b+'--'+h2+') coordinate ('+v['P']+')']
    elif kind=='circle':
        pos='($('+v['O']+')!1!'+v['angle']+':('+v['A']+')$)' if v.get('A') else '($('+v['O']+')+('+v['angle']+':'+v['r']+')$)'
        parts=[pos+' coordinate ('+v['P']+')']
    elif kind=='ellipse':parts=['($('+v['O']+')+({'+v['a']+'*cos('+v['angle']+')},{'+v['b']+'*sin('+v['angle']+')})$) coordinate ('+v['P']+')']
    else:raise ValueError('Phép dựng điểm chưa được nhận diện.')
    result='\\path\n    '+'\n    '.join(parts)+';'
    if kind in ('circle','ellipse'):
        if v.get('draw_circle'):
            if kind=='ellipse':shape='ellipse[x radius='+v['a']+',y radius='+v['b']+']'
            elif v.get('A'):shape='' 
            else:shape='circle[radius='+v['r']+']'
            if kind=='circle' and v.get('A'):
                result+='\n'+r'\draw let \p1=($('+v['A']+')-('+v['O']+r')$), \n1={veclen(\x1,\y1)} in ('+v['O']+r') circle[radius=\n1];'
            else:result+='\n\\draw ('+v['O']+') '+shape+';'
        if v.get('draw_segment'):result+='\n\\draw ('+v['O']+')--('+v['P']+');'
        if v.get('draw_arc'):
            if kind=='ellipse':result+='\n\\draw ($('+v['O']+')+('+v['a']+',0)$) arc[start angle=0,end angle='+v['angle']+',x radius='+v['a']+',y radius='+v['b']+'];'
            elif not v.get('A'):result+='\n\\draw ($('+v['O']+')+('+v['r']+',0)$) arc[start angle=0,end angle='+v['angle']+',radius='+v['r']+'];'
            else:raise ValueError('Vẽ cung cần nhập bán kính rõ ràng; bỏ ô điểm có sẵn hoặc tắt vẽ cung.')
    return result


def coordinate_commands(cartesian='',polar='',include_path=True):
    parts=[]
    for values,mode in ((cartesian,'cartesian'),(polar,'polar')):
        for entry in re.split(r'[,;\n]',values):
            if not entry.strip():continue
            fields=entry.strip().split('/')
            if len(fields)!=3:raise ValueError('Nhập theo dạng x/y/A hoặc góc/bán kính/B; ngăn bằng dấu phẩy.')
            first,second,name=fields;pos='('+expression(first)+(',' if mode=='cartesian' else ':')+expression(second)+')'
            parts.append(pos+' coordinate ('+point(name)+')')
    if not parts:raise ValueError('Chưa nhập tọa độ điểm.')
    return ('\\path\n    ' if include_path else '')+'\n    '.join(parts)+(';' if include_path else '')


def midpoint_batch(value):
    result=[]
    for token in re.split(r'[,;\n]',value):
        if not token.strip():continue
        pair,mid=token.strip().split('/',1)
        vertices=pair.split() if ' ' in pair else list(pair)
        if len(vertices)!=2:raise ValueError('Nhập AB/M hoặc A B/M cho trung điểm; tên nhiều chữ cần phân cách bằng khoảng trắng.')
        result.append(point_command('midpoint',{'A':vertices[0],'B':vertices[1],'P':mid}))
    return '\n'.join(result)


COMMON=r'\path (0,0) coordinate (O) (0,0) coordinate (A) (4,0) coordinate (B) (1,3) coordinate (C) (5,3) coordinate (D);'

# Twenty base recipes per family. Row A inserts code; row B adds editable scope
# parameters; row C supplies a complete runnable example. No inactive tool slots.
PLANE=[
('Đoạn thẳng',r'\draw (A)--(B);'),('Tam giác',r'\draw (A)--(B)--(C)--cycle;'),('Tứ giác',r'\draw (A)--(B)--(D)--(C)--cycle;'),
('Đường cao',r'\path ($(A)!(C)!(B)$) coordinate (H);\draw[dashed] (C)--(H);'),
('Trung tuyến',r'\path ($(A)!0.5!(B)$) coordinate (M);\draw (C)--(M);'),
('Phân giác',r'\path ($(A)!1cm!(B)$) coordinate (Ap) ($(A)!1cm!(C)$) coordinate (Aq) ($(Ap)!0.5!(Aq)$) coordinate (At);\draw (A)--(At);'),
('Trung trực',r'\path ($(A)!0.5!(B)$) coordinate (M) ($(M)!1!90:(B)$) coordinate (Mx);\draw (M)--(Mx);'),
('Góc vuông',r'\path pic[draw,angle radius=6pt]{right angle=B--A--C};'),
('Góc có số đo',r'\path pic[draw,"$60^\circ$",angle radius=12pt,angle eccentricity=1.6]{angle=B--A--C};'),
('Chấm và nhãn điểm',r'\foreach \p/\g in {A/210,B/-30,C/90}\path[draw,fill=white] (\p) circle (1pt) +(\g:9pt) node {$\p$};'),
('Giao hai đường',r'\path (intersection of A--D and B--C) coordinate (I);'),
('Đường thẳng kéo dài',r'\draw ($(A)!-0.3!(B)$)--($(A)!1.3!(B)$);'),
('Cạnh bằng nhau',r'\foreach \p/\q in {A/B,A/C}\draw ($(\p)!0.5!(\q)!4pt!90:(\p)$)--($(\p)!0.5!(\q)!4pt!-90:(\p)$);'),
('Hai gạch',r'\foreach \t in {.48,.52}\draw ($(A)!\t!(B)!4pt!90:(A)$)--($(A)!\t!(B)!4pt!-90:(A)$);'),
('Nhãn độ dài',r'\draw (A)--node[midway,sloped,above]{$4$ cm}(B);'),
('Đa giác đều',r'\draw (90:2)\foreach \a in {162,234,306,378}{--(\a:2)}--cycle;'),
('Hình vuông',r'\draw (0,0) rectangle (3,3);'),('Hình chữ nhật',r'\draw (0,0) rectangle (4,2);'),
('Tô miền',r'\fill[blue!15] (A)--(B)--(C)--cycle;'),('Lưới tọa độ',r'\draw[step=1,gray!25] (-1,-1) grid (5,4);')]

SPACE=[
('Hình hộp',r'\path (0,0) coordinate(A) (3,0) coordinate(B) (4,1) coordinate(C) (1,1) coordinate(D);\draw (A)--(B)--(C)--++(0,2)--++(-3,0)--++(-1,-1)--cycle (A)++(0,2)--++(3,0)--++(1,1) (B)--++(0,2);\draw[dashed] (A)--(D)--(C) (D)--++(0,2);'),
('Hình lập phương',r'\draw (0,0) rectangle (2,2) (0,2)--(1,3)--(3,3)--(3,1)--(2,0) (2,2)--(3,3);\draw[dashed] (0,0)--(1,1)--(3,1) (1,1)--(1,3);'),
('Chóp tam giác',r'\path (0,0) coordinate(A) (3,0) coordinate(B) (1,-1) coordinate(C) (1,3) coordinate(S);\draw (S)--(A)--(C)--(B)--(S)--(C);\draw[dashed] (A)--(B);'),
('Chóp tứ giác',r'\draw (0,0)--(3,0)--(4,1)--(2,4)--cycle (3,0)--(2,4);\draw[dashed] (0,0)--(1,1)--(4,1) (1,1)--(2,4);'),
('Hình trụ',r'\draw (0,0) arc[start angle=180,end angle=360,x radius=1.5,y radius=.45] (0,0)--(0,3) (3,0)--(3,3) (1.5,3) ellipse[x radius=1.5,y radius=.45];\draw[dashed] (0,0) arc[start angle=180,end angle=0,x radius=1.5,y radius=.45];'),
('Hình nón',r'\draw (0,0) arc[start angle=180,end angle=360,x radius=1.5,y radius=.45] (0,0)--(1.5,3)--(3,0);\draw[dashed] (0,0) arc[start angle=180,end angle=0,x radius=1.5,y radius=.45] (1.5,3)--(1.5,0);'),
('Hình cầu',r'\draw (0,0) circle(2) (-2,0) arc[start angle=180,end angle=360,x radius=2,y radius=.5];\draw[dashed] (-2,0) arc[start angle=180,end angle=0,x radius=2,y radius=.5];'),
('Nón cụt',r'\draw (0,0) arc[start angle=180,end angle=360,x radius=2,y radius=.5] (0,0)--(1,3) (4,0)--(3,3) (2,3) ellipse[x radius=1,y radius=.3];\draw[dashed] (0,0) arc[start angle=180,end angle=0,x radius=2,y radius=.5];'),
('Trục Oxyz',r'\draw[->] (0,0)--(3,0) node[right]{$x$};\draw[->](0,0)--(-1.5,-1) node[left]{$y$};\draw[->](0,0)--(0,3) node[above]{$z$};'),
('Mặt phẳng',r'\draw[fill=blue!10] (0,0)--(3,0)--(4,1.4)--(1,1.4)--cycle;'),
('Đường cao chóp',r'\path (1,3) coordinate(S) (1,0) coordinate(H);\draw[dashed] (S)--(H);'),
('Lăng trụ tam giác',r'\draw (0,0)--(3,0)--(1,-1)--cycle (0,0)--(0,3)--(3,3)--(3,0) (3,3)--(1,2)--(1,-1) (1,2)--(0,3);'),
('Thiết diện',r'\fill[orange!30] (0,1)--(3,1)--(4,2)--(1,2)--cycle;'),
('Cạnh khuất',r'\draw[dashed] (0,0)--(2,1)--(3,0);'),('Bán kính cầu',r'\draw[dashed] (0,0)--node[above]{$R$}(30:2);'),
('Đường kính',r'\draw[dashed] (-2,0)--(2,0);'),('Elip đáy',r'\draw (0,0) ellipse[x radius=2,y radius=.6];'),
('Trục hình trụ',r'\draw[dash dot] (0,-.5)--(0,3.5);'),('Đường sinh',r'\draw (1.5,0)--node[right]{$l$}(1.5,3);'),('Đỉnh và tâm',r'\path (0,0) coordinate(O) (0,3) coordinate(S);\fill (O) circle(1pt) (S) circle(1pt);')]

CIRCLES=[
('Đường tròn',r'\draw (O) circle[radius=2];'),('Elip',r'\draw (O) ellipse[x radius=3,y radius=1.5];'),
('Dây cung',r'\path (30:2) coordinate(P) (140:2) coordinate(Q);\draw (O) circle(2) (P)--(Q);'),
('Tiếp tuyến',r'\path (30:2) coordinate(P) ($(P)!1!-90:(O)$) coordinate(T);\draw (O) circle(2) ($(P)!-1!(T)$)--($(P)!1.5!(T)$);'),
('Hai tiếp tuyến',r'\path (0,0) coordinate(O) (4,0) coordinate(P) (60:2) coordinate(A) (-60:2) coordinate(B);\draw (O) circle(2) (A)--(P)--(B);'),
('Góc nội tiếp',r'\draw (O) circle(2) (120:2)--(-40:2)--(20:2);'),
('Góc ở tâm',r'\draw (O) circle(2) (20:2)--(O)--(120:2);'),('Cung tròn',r'\draw[very thick,blue] (20:2) arc[start angle=20,end angle=130,radius=2];'),
('Hình quạt',r'\filldraw[fill=blue!20] (O)--(20:2) arc[start angle=20,end angle=130,radius=2]--cycle;'),
('Hình viên phân',r'\filldraw[fill=blue!20] (20:2) arc[start angle=20,end angle=130,radius=2]--cycle;'),
('Vành khăn',r'\fill[blue!20,even odd rule] (O) circle(2) (O) circle(1.2);\draw (O) circle(2) (O) circle(1.2);'),
('Nửa đường tròn',r'\draw (-2,0) arc[start angle=180,end angle=0,radius=2]--cycle;'),
('Hai đường tròn',r'\draw (0,0) circle(2) (2.5,0) circle(1.5);'),('Tiếp xúc ngoài',r'\draw (0,0) circle(2) (3,0) circle(1);'),
('Tiếp xúc trong',r'\draw (0,0) circle(2) (1,0) circle(1);'),('Đồng tâm',r'\draw (O) circle(2) (O) circle(1);'),
('Điểm trên tròn',r'\path (45:2) coordinate(M);\fill (M) circle(1.5pt);'),('Điểm trên elip',r'\path ({3*cos(45)},{1.5*sin(45)}) coordinate(M);\fill (M) circle(1.5pt);'),
('Cung elip',r'\draw (3,0) arc[start angle=0,end angle=140,x radius=3,y radius=1.5];'),('Trục elip',r'\draw[dashed] (-3,0)--(3,0) (0,-1.5)--(0,1.5);')]

GRAPHS=[
('Hệ trục',r'\draw[->] (-2,0)--(3,0) node[right]{$x$};\draw[->](0,-2)--(0,3) node[above]{$y$};'),
('Đường thẳng',r'\draw[blue,domain=-2:2] plot (\x,{.5*\x+1});'),('Parabol',r'\draw[blue,domain=-1.7:1.7,samples=80] plot (\x,{\x*\x});'),
('Hàm bậc ba',r'\draw[blue,domain=-1.7:1.7,samples=90] plot (\x,{\x^3-2*\x});'),('Hàm trị tuyệt đối',r'\draw[blue,domain=-2:2] plot (\x,{abs(\x)});'),
('Hàm căn',r'\draw[blue,domain=0:4,samples=80] plot (\x,{sqrt(\x)});'),('Hàm nghịch đảo',r'\draw[blue,domain=.3:3,samples=80] plot (\x,{1/\x});\draw[blue,domain=-3:-.3,samples=80] plot (\x,{1/\x});'),
('Hàm sin',r'\draw[blue,domain=-3.14:3.14,samples=100] plot (\x,{sin(\x r)});'),('Hàm cos',r'\draw[blue,domain=-3.14:3.14,samples=100] plot (\x,{cos(\x r)});'),
('Hàm mũ',r'\draw[blue,domain=-2:1.5,samples=80] plot (\x,{exp(\x)});'),('Logarit',r'\draw[blue,domain=.15:4,samples=80] plot (\x,{ln(\x)});'),
('Điểm trên đồ thị',r'\fill[red] (1,1.5) circle(1.5pt) node[above]{$M$};'),('Đường gióng',r'\draw[dashed] (2,0)--(2,2)--(0,2);'),
('Tiệm cận đứng',r'\draw[dashed] (1,-2)--(1,3);'),('Tiệm cận ngang',r'\draw[dashed] (-3,1)--(3,1);'),
('Bảng biến thiên',r'\draw (0,0) rectangle (6,2) (0,1)--(6,1) (1,0)--(1,2);\node at(.5,1.5){$x$};\node at(.5,.5){$y$};\draw[->] (1.5,.2)--(3.2,.8);\draw[->] (3.5,.8)--(5.5,.2);'),
('Bảng dấu',r'\draw (0,0) rectangle (6,1.5) (0,.75)--(6,.75) (1,0)--(1,1.5);\node at(.5,1.1){$x$};\node at(.5,.35){$f(x)$};\foreach \x/\t in {2/+,3.5/0,5/-}\node at(\x,.35){$\t$};'),
('Lưới đồ thị',r'\draw[step=.5,gray!20] (-2,-2) grid (3,3);'),('Miền tích phân',r'\fill[blue!20] (0,0)--plot[domain=0:2] (\x,{\x*\x/2})--(2,0)--cycle;'),('Đường tham số',r'\draw[domain=0:360,samples=120] plot ({2*cos(\x)},{sin(\x)});')]

DIAGRAMS=[
('Biểu đồ cột',r'\draw[->] (0,0)--(5,0);\draw[->](0,0)--(0,4);\foreach \x/\h in {1/2,2/3,3/1.5,4/3.5}\fill[blue!50] (\x-.25,0) rectangle (\x+.25,\h);'),
('Cột ghép',r'\foreach \x/\a/\b in {1/2/3,2/3/2,3/1/2.5}\fill[blue!50] (\x-.3,0) rectangle (\x-.05,\a);\foreach \x/\a/\b in {1/2/3,2/3/2,3/1/2.5}\fill[orange!60] (\x+.05,0) rectangle (\x+.3,\b);'),
('Đường gấp khúc',r'\draw[blue,thick] (0,1)--(1,2)--(2,1.5)--(3,3)--(4,2);'),('Biểu đồ tròn',r'\foreach \a/\b/\c in {0/90/blue,90/210/orange,210/360/green}\fill[\c!50] (0,0)--(\a:2) arc[start angle=\a,end angle=\b,radius=2]--cycle;'),
('Chú giải',r'\fill[blue!50] (0,0) rectangle(.4,.25);\node[right] at(.5,.12){Nhóm A};'),('Nhãn trục',r'\node[below] at(2,0){Thời gian};\node[rotate=90] at(-.5,2){Số lượng};'),
('Sơ đồ khối',r'\node[draw,rounded corners] (s) at(0,0){Bắt đầu};\node[draw] (p) at(0,-1.5){Xử lý};\draw[->] (s)--(p);'),
('Khối điều kiện',r'\node[draw,diamond,aspect=2] at(0,0){Điều kiện};'),('Mũi tên cong',r'\draw[->] (0,0) to[bend left=30] (3,0);'),
('Cây nhị phân',r'\node {Gốc} child{node{A}} child{node{B}};'),('Sơ đồ ba nhánh',r'\node {Gốc} child{node{A}} child{node{B}} child{node{C}};'),
('Sơ đồ Venn',r'\draw[fill=blue!15,fill opacity=.5] (0,0) circle(1.5);\draw[fill=orange!15,fill opacity=.5] (1.8,0) circle(1.5);'),
('Đường thời gian',r'\draw[->] (0,0)--(6,0);\foreach \x in {1,...,5}\draw (\x,-.1)--(\x,.1) node[above]{$\x$};'),
('Bảng ô vuông',r'\draw[step=1] (0,0) grid (5,3);'),('Biểu đồ ngang',r'\foreach \y/\w in {1/2,2/3.5,3/2.8}\fill[blue!50] (0,\y-.3) rectangle (\w,\y+.3);'),
('Thanh tiến độ',r'\draw[rounded corners] (0,0) rectangle(5,.5);\fill[blue!50,rounded corners] (0,0) rectangle(3,.5);'),
('Nhãn dữ liệu',r'\foreach \x/\y in {1/2,2/3,3/1.5}\node[above] at(\x,\y){$\y$};'),('Hộp chú thích',r'\node[draw,fill=yellow!15,align=left,text width=3cm] at(0,0){Nội dung chú thích};'),
('Liên kết vuông góc',r'\draw[->] (0,0)-|(3,-2);'),('Liên kết chữ S',r'\draw[->] (0,0) to[out=0,in=180] (3,2);')]

REAL=[
('Ngôi nhà',r'\draw[fill=orange!20] (0,0) rectangle(3,2);\draw[fill=red!30] (-.3,2)--(1.5,3.5)--(3.3,2)--cycle;\draw[fill=brown!40] (1,0) rectangle(2,1.4);'),
('Cây',r'\fill[brown!60] (-.15,0) rectangle(.15,2);\fill[green!50!black] (0,2.5) circle(1);'),
('Cột cờ',r'\draw[line width=3pt] (0,0)--(0,4);\fill[red!70] (0,4)--(1.5,3.6)--(0,3.2)--cycle;'),
('Cầu thang',r'\draw[thick] (0,0)--(0,.5)--(.5,.5)--(.5,1)--(1,1)--(1,1.5)--(1.5,1.5)--(1.5,2)--(2,2);'),
('Cái thang',r'\draw[thick] (0,0)--(1,3) (.4,0)--(1.4,3);\foreach \t in {.2,.4,.6,.8}\draw ($(0,0)!\t!(1,3)$)--($(0.4,0)!\t!(1.4,3)$);'),
('Ô tô',r'\draw[fill=blue!30,rounded corners] (0,.4) rectangle(3,1.2);\draw (0.5,1.2)--(1,2)--(2,2)--(2.5,1.2);\fill (.6,.4) circle(.35) (2.4,.4) circle(.35);'),
('Thuyền',r'\fill[brown!50] (-1.5,0)--(-1,-.7)--(1,-.7)--(1.5,0)--cycle;\draw (0,0)--(0,3);\fill[orange!40] (.1,.2)--(.1,2.8)--(1.5,.2)--cycle;'),
('Người',r'\draw (0,2.5) circle(.35) (0,2.15)--(0,1) (-.7,1.7)--(.7,1.7) (0,1)--(-.6,0) (0,1)--(.6,0);'),
('Mặt trời',r'\fill[yellow!70!orange] (0,0) circle(.6);\foreach \a in {0,30,...,330}\draw[orange] (\a:.8)--(\a:1.1);'),
('Đồng hồ',r'\draw (0,0) circle(1.5);\foreach \a in {0,30,...,330}\draw (\a:1.3)--(\a:1.45);\draw[thick] (0,0)--(90:1.1) (0,0)--(30:.7);'),
('Tháp',r'\draw[fill=gray!20] (-.4,0)--(.4,0)--(.2,3)--(-.2,3)--cycle;\draw (-.2,3)--(0,3.5)--(.2,3);'),
('Cầu',r'\draw[very thick] (-3,1)--(3,1);\draw (-3,0) parabola bend(0,2.5) (3,0);\foreach \x in {-2,-1,0,1,2}\draw (\x,1)--(\x,{2.5-2.5*\x*\x/9});'),
('Diều',r'\draw[fill=orange!30] (0,2)--(-1,0)--(0,-1)--(1,0)--cycle;\draw (0,-1) ..controls (-1,-2) and (1,-2)..(0,-3);'),
('Bể nước',r'\draw[fill=blue!15] (0,0) rectangle(3,2);\fill[blue!30] (0,0) rectangle(3,1.3);'),
('Ống cống',r'\draw[fill=gray!25] (0,0) ellipse[x radius=.6,y radius=1];\draw (0,1)--(3,1) arc[start angle=90,end angle=-90,x radius=.6,y radius=1]--(0,-1);'),
('Quả bóng',r'\shade[ball color=orange!70] (0,0) circle(1.5);'),('Mặt đất',r'\draw[thick] (-3,0)--(3,0);\foreach \x in {-3,-2.7,...,3}\draw (\x,0)--++(-.2,-.2);'),
('Tòa nhà',r'\draw[fill=gray!15] (0,0) rectangle(2,4);\foreach \x in {.4,1.2}\foreach \y in {.6,1.5,2.4,3.3}\draw[fill=blue!20] (\x,\y) rectangle++(.4,.5);'),
('Biển báo',r'\draw[thick] (0,0)--(0,2);\draw[fill=yellow!40] (-1,2)--(0,3.5)--(1,2)--cycle;'),('Núi',r'\fill[green!30!black] (-3,0)--(-1,3)--(0,1.5)--(1,2.5)--(3,0)--cycle;')]

STYLES=[
('Nét liền',r'\tikzset{net/.style={draw,thick}}'),('Nét đứt',r'\tikzset{net/.style={draw,dashed}}'),('Mũi tên',r'\tikzset{tia/.style={->,>=stealth}}'),
('Điểm',r'\tikzset{diem/.style={circle,draw,fill=white,inner sep=1pt}}'),('Nhãn',r'\tikzset{nhan/.style={font=\footnotesize,fill=white,inner sep=1pt}}'),
('Tô màu',r'\tikzset{mien/.style={fill=blue!15,draw=blue!60!black}}'),('Lưới',r'\tikzset{luoi/.style={step=1,gray!20}}'),
('Pic tam giác',r'\tikzset{tamgiac/.pic={\draw (0,0)--(3,0)--(1,2)--cycle;}}\pic{tamgiac};'),
('Pic cây',r'\tikzset{cay/.pic={\fill[brown](-.1,0)rectangle(.1,1);\fill[green!50!black](0,1.5)circle(.6);}}\pic{cay};'),
('Pic tham số',r'\tikzset{hop/.pic={\draw (0,0) rectangle (#1,1);}}\pic{hop=3};'),
('Điểm nút',r'\node[draw,circle] at(0,0){$A$};'),('Hộp bo góc',r'\node[draw,rounded corners,fill=blue!10] at(0,0){Nội dung};'),
('Mũi tên hai đầu',r'\draw[<->] (0,0)--(3,0);'),('Nét chấm',r'\draw[dotted,thick] (0,0)--(3,0);'),
('Đường Bézier',r'\draw (0,0)..controls(1,2)and(2,-1)..(3,1);'),('Đường mượt',r'\draw[smooth] plot coordinates{(0,0)(1,2)(2,1)(3,3)};'),
('Xoay nhóm',r'\begin{scope}[rotate=30]\draw(0,0)rectangle(3,1);\end{scope}'),('Tịnh tiến nhóm',r'\begin{scope}[shift={(2,1)}]\draw(0,0)circle(1);\end{scope}'),
('Phóng nhóm',r'\begin{scope}[scale=.8,transform shape]\draw(0,0)rectangle(3,2);\end{scope}'),('Cắt miền',r'\begin{scope}\clip(0,0)rectangle(3,2);\draw[step=.3](-1,-1)grid(4,3);\end{scope}')]


def base_recipes(category):
    if category==0:return PLANE
    if category==1:return PLANE
    if category==2:return SPACE
    if category==3:return CIRCLES
    if category==4:return GRAPHS
    if category==5:return DIAGRAMS
    if category in (6,9):return REAL
    if category==7:
        colors=['blue','green','orange','red','violet']
        return [('Khung '+color+' – '+str(i+1),r'\node[draw='+color+r'!65!black,fill='+color+r'!7,rounded corners='+str(i+1)+r'pt,text width=4cm,align=left,inner sep=8pt] at(0,0){Nội dung hộp};') for color in colors for i in range(4)]
    return STYLES


def recipe(category,index,row=0,scale='1',dx='0',dy='0',color='blue'):
    label,body=base_recipes(category)[index]
    if row==1:
        if not re.fullmatch(r'[A-Za-z0-9!]+',color):raise ValueError('Màu TikZ không hợp lệ.')
        body=r'\begin{scope}[shift={('+expression(dx)+','+expression(dy)+')},scale='+expression(scale)+',every path/.append style={color='+color+'}]\n'+body+'\n'+r'\end{scope}'
    if row==2:
        if category==8 and index<7:
            demos=[r'\draw[net](A)--(B)--(C);',r'\draw[net](A)--(B)--(C);',r'\draw[tia](A)--(B);',r'\node[diem] at (C){};',r'\node[nhan] at(C){$C$};',r'\path[mien](A)--(B)--(C)--cycle;',r'\draw[luoi](0,0)grid(4,3);']
            body+='\n'+demos[index]
        header=drawing(scale,'a=3, b=2')
        body=header.replace('\t',COMMON+'\n'+body)
    return label,body


PREAMBLE=r'''\documentclass[border=5pt,varwidth]{standalone}
\usepackage[T5]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage[vietnamese]{babel}
\usepackage{tikz,amsmath,amssymb,graphicx,varwidth,multicol,enumitem}
\usetikzlibrary{calc,angles,quotes,intersections,patterns,math,arrows.meta,shapes.geometric,decorations.markings,positioning,arrows,decorations.text,decorations.pathmorphing,backgrounds,fit,fadings,shapes.symbols,through,trees}
'''

PREVIEW_MACROS=r'''
\providecommand{\loigiai}[1]{\par\smallskip\textbf{Lời giải. }#1\par}
\providecommand{\choice}[4]{\begin{enumerate}[label=\Alph*.]\item #1\item #2\item #3\item #4\end{enumerate}}
\providecommand{\choiceTF}[4]{\begin{enumerate}[label=\alph*)]\item #1\item #2\item #3\item #4\end{enumerate}}
\providecommand{\shortans}[2][]{\fbox{#2}}
\providecommand{\True}{\ensuremath{\checkmark}\,}
\providecommand{\heva}[1]{\left\{\begin{aligned}#1\end{aligned}\right.}
\providecommand{\hoac}[1]{\left[\begin{aligned}#1\end{aligned}\right.}
\providecommand{\chtn}{\par\textbf{Trắc nghiệm}\par}
\providecommand{\chtf}{\par\textbf{Đúng sai}\par}
\providecommand{\chtln}{\par\textbf{Trả lời ngắn}\par}
\providecommand{\chtl}{\par\textbf{Tự luận}\par}
\newenvironment{ex}{\par\medskip}{\par}
\newenvironment{bt}{\par\medskip}{\par}
\newenvironment{vd}{\par\medskip}{\par}
\newenvironment{itemchoice}{\begin{enumerate}[label=\alph*)]}{\end{enumerate}}
\newcommand{\itemch}{\item}
\newenvironment{listEX}[1][1]{\begin{multicols}{#1}\begin{enumerate}}{\end{enumerate}\end{multicols}}
\providecommand{\immini}[2]{\begin{minipage}{.55\linewidth}#1\end{minipage}\hfill\begin{minipage}{.4\linewidth}\centering#2\end{minipage}}
'''
