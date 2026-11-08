import json
from pathlib import Path
import tempfile
import unittest
import mathtikz_pro as m
from tex_dependencies import balanced, dependencies, render_dependencies
from external_library import contained_file, read_folder, search_text


class DependencyTests(unittest.TestCase):
    def test_nested_macro_and_inline_comments_are_preserved(self):
        source='\\tikzset{tree/.pic={\n\\fill[brown] (0,0) % trunk\n--(1,1) node {a {b {c {d}}}};\n}}\n'
        result=m.extract_tex_deps(source)
        self.assertEqual(result,source.strip())
        self.assertTrue(balanced(result))

    def test_old_flattened_truncated_macro_does_not_break_render(self):
        source='\\definecolor{tree}{rgb}{0,1,0}\n\\tikzset{tree/.pic={ \\fill (0,0)% truncated comment and all closing braces }}'
        self.assertFalse(balanced(source))
        result=render_dependencies(source)
        self.assertEqual(result,r'\definecolor{tree}{rgb}{0,1,0}')
        self.assertTrue(balanced(result))

    def test_long_macro_is_not_cut_and_escaped_braces_are_not_groups(self):
        source='\\tikzset{a/.pic={\\node{'+('x'*6000)+r'\{\}};}}'
        self.assertEqual(dependencies(source),source)
        self.assertTrue(balanced(source))

    def test_inside_figure_definitions_stay_inside_figure(self):
        source=r'\definecolor{a}{rgb}{1,0,0}'+'\n'+r'\begin{tikzpicture}\tikzset{a/.pic={\draw (0,0)--(1,1);}}\end{tikzpicture}'
        self.assertEqual(m.extract_tex_deps(source),r'\definecolor{a}{rgb}{1,0,0}')

    def test_valid_unknown_preamble_is_preserved_for_existing_figures(self):
        source=r'\custommacro{keep me}'
        self.assertEqual(render_dependencies(source),source)


class ExportedFolderTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=Path(__file__).parents[1])
        self.root=Path(self.temp.name)/'kho-tikz'
        self.root.mkdir()
        (self.root/'hinh').mkdir();(self.root/'anh').mkdir()
        (self.root/'hinh'/'car.tex').write_text(r'\begin{tikzpicture}\draw (0,0)--(1,1);\end{tikzpicture}',encoding='utf-8')
        (self.root/'anh'/'car.png').write_bytes(b'preview')
        self.row={'id':'one','ten':'Xe cứu hỏa','loai':'thuc-te','khoi':'8',
            'ma':'hinh/car.tex','anh':'anh/car.png','tuKhoa':'phòng cháy','chuDe':'Ứng dụng'}
        self.write_index([self.row])

    def tearDown(self):self.temp.cleanup()

    def write_index(self,items):
        (self.root/'index.json').write_text(json.dumps({'phienBan':1,'hinh':items}),encoding='utf-8')

    def test_reads_real_export_schema_and_caches_thumbnail_outside_source(self):
        before={str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        cache=Path(self.temp.name)/'cache'
        figs,warnings=read_folder(self.root,m.extract_tex_deps,thumbnail_dir=cache)
        self.assertEqual(warnings,[])
        self.assertEqual(figs[0]['name'],'Xe cứu hỏa')
        self.assertEqual(figs[0]['lop'],'Lớp 8')
        self.assertTrue(figs[0]['_external'])
        self.assertIn('phong chay',figs[0]['_search'])
        self.assertEqual((cache/(figs[0]['id']+'.png')).read_bytes(),b'preview')
        after={str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before,after)

    def test_stable_identity_and_updated_code_after_reload(self):
        first,_=read_folder(self.root,m.extract_tex_deps)
        (self.root/'hinh'/'car.tex').write_text('updated',encoding='utf-8')
        second,_=read_folder(self.root,m.extract_tex_deps)
        self.assertEqual(first[0]['id'],second[0]['id'])
        self.assertEqual(second[0]['code'],'updated')

    def test_missing_one_file_does_not_hide_other_figures(self):
        self.write_index([self.row,dict(self.row,id='two',ma='missing.tex')])
        figs,warnings=read_folder(self.root,m.extract_tex_deps)
        self.assertEqual(len(figs),1);self.assertEqual(len(warnings),1)

    def test_paths_cannot_escape_the_library(self):
        for path in ('../secret.tex','C:/secret.tex','/secret.tex',r'..\secret.tex'):
            with self.assertRaises(ValueError):contained_file(self.root,path)

    def test_cancel_stops_before_more_files_are_read(self):
        with self.assertRaises(InterruptedError):read_folder(self.root,m.extract_tex_deps,lambda:True)


if __name__=='__main__':unittest.main()
