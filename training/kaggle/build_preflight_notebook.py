"""Generate the self-contained Kaggle runtime inventory notebook."""
from pathlib import Path

import nbformat


def build_notebook():
    notebook=nbformat.v4.new_notebook()
    notebook.metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},
                       'language_info':{'name':'python'},
                       'kaggle':{'isInternetEnabled':False,'language':'python'}}
    notebook.cells=[nbformat.v4.new_markdown_cell('''# Forge — Kaggle GPU preflight

هذا الدفتر يفحص بيئة Kaggle فقط. لا يثبت حزمًا، لا يحمل بيانات أو موديلات، ولا يبدأ التدريب.

فعّل GPU المتاح في إعدادات جلسة Kaggle، ثم شغّل الخلية. الإنترنت ليس مطلوبًا لهذا الفحص.
النتيجة تُحفظ في `kaggle-preflight-report.json` داخل مجلد العمل. حمّلها وأرسلها في المحادثة.

الذاكرة المذكورة تخص كل GPU منفردًا؛ وجود كرتين لا يجعل مجموع الذاكرة متاحًا تلقائيًا لموديل واحد.
هذا جرد للبيئة وليس اختبار ذاكرة فعليًا للتدريب أو موافقة على البيانات. لا يحتاج رموز دخول أو أسرارًا.
إذا أعدت تشغيل الخلية بعد إنشاء التقرير، احذف التقرير السابق بنفسك أو استعمل جلسة جديدة؛ لن يُستبدل الملف تلقائيًا.
'''),nbformat.v4.new_code_cell(Path(__file__).with_name('preflight.py').read_text(encoding='utf-8'))]
    return notebook


if __name__=='__main__':
    target=Path(__file__).with_name('Forge-Kaggle-preflight.ipynb')
    with target.open('x',encoding='utf-8') as stream:
        nbformat.write(build_notebook(),stream)
    print(target.resolve())
