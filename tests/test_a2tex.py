import unittest
import io
import zipfile
from a2tex_core import *
import a2tex_tikz as tk
from a2tex_project import *

class A2TexCoreTests(unittest.TestCase):
    def test_formula_preserves_tikz_literals_and_text(self):
        picture=r'\begin{tikzpicture}\draw (0,0)..controls(1,2)and(2,1)..(3,0);\end{tikzpicture}'
        text='$x  +  y+\\text{hai  từ}$\n'+picture+'\n'+r'\verb|x² % y|'
        result=formula(text,'B2');self.assertIn(picture,result);self.assertIn(r'\text{hai  từ}',result);self.assertIn(r'\verb|x² % y|',result);self.assertIn('$x + y+',result)
        self.assertIn(picture,formula(text,'B7'))
    def test_comment_cleanup_retains_literal_and_id(self):
        text='\\begin{ex}%[ID]\nNội dung % bỏ\n'+r'\verb|100%|'+ '\n\\begin{verbatim}\n100% literal\n\\end{verbatim}\n\\end{ex}'
        result=clean_comments(text);self.assertIn('%[ID]',result);self.assertNotIn('% bỏ',result);self.assertIn('100% literal',result);self.assertIn(r'\verb|100%|',result)
    def test_equation_conversions_do_not_double_math(self):
        text='$'+wrap('a &= b \\\\ &= c','aligned')+'$'
        flat=equations(text,'D7');self.assertTrue(flat.startswith('$$a'));self.assertNotIn('$$$',flat)
        array=equations(text,'D9');self.assertTrue(array.startswith(r'\begin{eqnarray*}'));self.assertFalse(array.endswith('$'))
        aligned=equations(array,'D8');self.assertTrue(aligned.startswith('$'+r'\begin{aligned}'))
    def test_raw_questions_options_solutions_preserved(self):
        text='Câu 1. Tính $2+2$.\nA. 1\nB. 2\nC. 3\nD. 4\nLời giải: Cộng hai số.\nBài 2. Giải $x=3$.'
        result=text_questions(text);self.assertEqual(len(questions(result)),2);self.assertIn(r'\choice',result);self.assertIn('Cộng hai số.',result);self.assertNotIn(r'\True',result)
        self.assertIn(r'\begin{bt}',result)
        with self.assertRaises(ValueError):text_questions('Câu 1. A. 1\nB. 2','TN')
    def test_exam_never_truncates_or_discards_question_contents(self):
        text=wrap('Essay '+r'\loigiai{Proof}', 'bt')+'\n% between\n'+wrap('Choice'+r'\choice{A}{B}{C}{D}', 'ex')+'\n'+wrap('Short '+r'\shortans{42}', 'ex')
        result=normalize_exam(text,'oly','vd',True);self.assertEqual(len(questions(result)),3)
        for value in ('Essay','Proof','Choice','Short','42','% between'):self.assertIn(value,result)
        self.assertNotIn(r'\True',result);self.assertIn('% '+r'\shortans',result)
    def test_ts_extract_reports_missing_keeps_nested_groups(self):
        first=wrap(r'$x$\loigiai{a{b}c}', 'ex');second=wrap('Second', 'bt')
        result,missing=extract_ts10([('a.tex',first+second),('b.tex',first)],2,'vd',False)
        self.assertEqual(missing,['b.tex']);self.assertEqual(len(result),1);self.assertIn('Second',next(iter(result.values())))
    def test_exports_are_safe_names_and_utf8_bom(self):
        data=zip_files({'../a.tex':'nội dung'})
        with zipfile.ZipFile(io.BytesIO(data)) as z:self.assertNotIn('/',z.namelist()[0]);self.assertEqual(z.read(z.namelist()[0]).decode(),'nội dung')
        self.assertTrue(filenames_csv(['=SUM(A1)']).startswith(b'\xef\xbb\xbf'));self.assertIn("'=SUM",filenames_csv(['=SUM(A1)']).decode('utf-8-sig'))
    def test_transformations_leave_original_answers_and_figures(self):
        original=wrap(r'Question $2,5$.'+'\n'+r'\choice{A}{B}{C}{D}\loigiai{Original.}', 'ex')
        for code in ['format','B2','B4','B6','B7','B10','B11','B12','D1','D2','D3']:
            result=apply_tool(original,code)
            for value in ('Question','Original.',r'\choice{A}{B}{C}{D}'):self.assertIn(value,result)
    def test_tikz_reflection_and_homothety_are_centered_correctly(self):
        central=tk.point_command('central',{'O':'O','A':'A','P':"A'"});self.assertIn('(O)!-1!(A)',central)
        homo=tk.point_command('homothety',{'O':'O','A':'A','P':'P','k':'-2'});self.assertIn('(O)!-2!(A)',homo)
        axial=tk.point_command('axial',{'A':'A','B':'B','C':'C','H':'H','P':'P'});self.assertIn('(H)!-1!(A)',axial)
    def test_circle_and_ellipse_optional_drawing(self):
        result=tk.point_command('circle',{'O':'O','r':'3','A':'A','angle':'45','P':'M','draw_circle':True,'draw_segment':True})
        self.assertIn(r'\n1={veclen(\x1,\y1)}',result);self.assertIn('circle[radius=\\n1]',result);self.assertIn('(O)--(M)',result)
        for bad in ['A;\\end{document}','(A)','']:
            with self.assertRaises(ValueError):tk.point(bad)
    def test_catalog_has_600_populated_tools(self):
        for category in range(10):
            self.assertEqual(len(tk.base_recipes(category)),20)
            for row in range(3):
                for index in range(20):
                    label,code=tk.recipe(category,index,row);self.assertTrue(label);self.assertTrue(code)
                    self.assertNotIn(r'\tkz',code);self.assertNotIn('axis}',code)
                    if row==2:self.assertIn(r'\begin{tikzpicture}',code)
    def test_project_has_version_validation_and_rejects_keys(self):
        self.assertEqual(validate_project({'format':'a2tex-project','version':1})['version'],1)
        with self.assertRaises(ValueError):validate_project({'format':'a2tex-project','version':2})
        with self.assertRaises(ValueError):validate_project({'format':'a2tex-project','version':1,'settings':{'api_key':'x'}})
    def test_preview_local_document_and_full_source(self):
        body,cfg=preview_source('Text $x$',{'latex_cmd':'local','api_key':'unused'});self.assertTrue(cfg['_fragment_mode']);self.assertEqual(body,'Text $x$');self.assertEqual(cfg['latex_cmd'],'local')
        full=r'\documentclass{article}\begin{document}Text\end{document}';body,cfg=preview_source(full,{});self.assertEqual(body,'Text');self.assertEqual(cfg['full_preamble'],r'\documentclass{article}')
        document=exam_document('Text',FIELDS);self.assertIn(r'\begin{document}',document);self.assertIn('ĐỀ KIỂM TRA',document)
        self.assertEqual(exam_document(full,FIELDS),full)

    def test_literal_format_and_comment_math_are_preserved(self):
        literal=r'\begin{verbatim}'+'\n  two  spaces % literal\n'+r'\end{verbatim}'
        self.assertIn(literal,format_code(literal))
        self.assertEqual(formula('% x² + y²\nText','B1'),'% x² + y²\nText')
        self.assertEqual(formula('$'+wrap('a&=b','aligned')+'$','B14'),'$'+wrap('a&=b','aligned')+'$')
        result=formula(r'$\left\{'+wrap('a&=b','aligned')+r'\right.$','B13');self.assertIn(r'\heva{',result);self.assertNotIn(r'\right.',result)
    def test_raw_tikz_is_wrapped_but_mixed_text_is_not(self):
        body,_=preview_source(r'\draw (0,0)--(1,1);',{});self.assertIn(r'\begin{tikzpicture}',body)
        body,_=preview_source('Text $x$',{});self.assertEqual(body,'Text $x$')

    def test_comment_removal_keeps_technical_line_join(self):
        text=r'\newcommand{\test}{a% explanation'+'\nb}'
        self.assertEqual(clean_comments(text),r'\newcommand{\test}{a%'+'\nb}')
