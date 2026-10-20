# المرحلة 5 — جودة البرمجيات: التقرير النهائي

## النطاق والنتيجة

أنجزت بنود المرحلة 5: المقاييس الساكنة للغتين، تعريف التكرار ومؤشرات الديون، مقارنة الأدوات بالمودل الأصلي على ground truth معلّم، وفحص اقتراحات إصلاح ثغرات معروفة باختبارات فعلية. **إتمام التقييم لا يعني أن جميع نتائج المودل أو إصلاحاته صحيحة.**

لم يبدأ تدريب ولم يلمس تشغيل Kaggle. استُعمل Qwen2.5-Coder-7B-Instruct الأصلي، GGUF Q4_K_M على llama.cpp b10999. بصمة المودل الكاملة: `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c`؛ التثبيت المحلي للمودل/العملية تحقق في `section5-20261020/study/provenance.json`، مع hashes tokenizer/chat-template ومعرّفات صور Docker.

## 1. المقاييس والالتزام بالمعايير

`quality.scan` و`/api/quality/scan` يعيدان `metrics` و`skipped_files` و`scan_limited` بالإضافة للحقول القديمة. الواجهة تعرض الملخص والتحذير عند نقص القياس وتفاصيل JSON والأدوات. لا auto-fix أو تنفيذ/import لكود الهدف.

| النطاق المقاس | الملفات | مخالفات القواعد المختارة | blocks بتعقيد > 10 | أسطر مكررة |
|---|---:|---:|---:|---:|
| backend/app، Python وملف CJS للأداة | 55 | 120 | 69 | 88 |
| frontend/src، بما فيه الاختبارات | 37 | 5 | 22 | 0 بهذه الخوارزمية |

هذه نتائج snapshot، وليست عدد bugs مثبتة ولا دليلاً على خلو الواجهة من التكرار الدلالي. الأدلة: `backend-quality-final.json` و`frontend-quality-final-v2.json` داخل `section5-20261020/`؛ كل ملف مربوط بـSHA-256 للنص المقاس. التقارير السابقة محفوظة كتاريخ، لا تحل محل القياس النهائي.

### Python

- Radon 6.0.1: SLOC، Cyclomatic Complexity، وMI التجريبي. تشمل الدوال الداخلية وmethods وinner classes دون تكرار نفس block.
- Ruff 0.15.22: E4,E7,E9,F فقط، باستخدام stdin و`--isolated --no-cache`، دون قراءة إعدادات المشروع.

### JavaScript / TypeScript / JSX / TSX / MJS / CJS

- parser الحقيقي TypeScript من dependency المثبتة في frontend؛ الإصدار الفعلي محفوظ في `metrics.tools.typescript.version`.
- مقاييس مخصصة فوق Compiler AST: لكل function/method/arrow/accessor يبدأ CC من 1؛ if/loops/case/catch/ternary/`&&`/`||`/`??` تضيف 1. الدوال الداخلية مستقلة؛ القرارات على مستوى module ليست function CC.
- القواعد المختارة: `explicit-any` و`loose-equality` و`var-declaration`، بالإضافة للإبلاغ عن syntax errors. ليست ESLint شاملاً أو typecheck للمشروع بكل اعتمادياته.
- SLOC من أسطر tokens في شجرة parser دون التعليقات/الفراغات؛ إصلاح خاص يضمن أن template interpolation لا يمتص التعليقات التالية كـtokens وهمية.
- MI مؤشر تجريبي مخصص: `max(0,min(100,100*(171-5.2*ln(V)-0.23*G-16.2*ln(L))/171))`؛ `L`=SLOC، `G` مجموع function CC أو 1 للملف الخالي من functions، `V=N*log2(n)` من tokens (identifiers/literals operands والباقي operators). ليس Radon MI ولا تصح مقارنة أرقامه مباشرة بين اللغتين؛ ملف بلا حجم/SLOC يعاد له 100 اصطلاحاً.
- التحليل يقرأ snapshots من stdin، لا ينفذ الكود ولا يحمل imports/config/plugins من المشروع المفحوص. غياب Node/TypeScript يظهر كقياس جزئي، لا صفر.

### التكرار والديون التقنية

نافذة 6 أسطر غير فارغة بعد strip؛ تطابق تام داخل عائلة لغة واحدة، مع اتحاد مواقع الأسطر لمنع تضخيم النسبة. لا token-renaming أو semantic clones. حد 100000 نافذة و100 مجموعة تفاصيل/100 موقع لكل مجموعة، مع flags للاقتصاص. مؤشرات الديون هي أعداد منفصلة للقواعد والتعقيد والتكرار؛ **لا تحويل غير معاير إلى ساعات إصلاح** (`remediation_hours=null`). حد المصادر 500 ملف/250000 byte للملف، وعدم الوصول أو الاقتصاص أو غياب الأدوات يجعل النقص ظاهراً.

## 2. المقارنة مع ground truth

عينة تطوير صناعية صغيرة ومعلّمة مسبقاً: `evaluation/section5/cases.json`، 12 حالة: 8 findings موجبة (4 أمنية + 4 قواعد جودة)، و4 negative controls. فيها Python وTypeScript؛ corpus hash: `84a256c6fa5ea5ee0dbbcdae6467627fb9ef70fd573f5c3ac88dee0ca7f11d17`.

الطلب يحتوي source وlanguage وcontract وقائمة قواعد موحدة فقط؛ لا gold labels ولا tests ولا إصلاح reference. temperature=0، seed=17، max_tokens=768. كل request/response خام محفوظ؛ لا تعديل يدوي لإصلاحات المودل. `finish_reason=stop` وschema وحالة القياس تتحقق قبل الحساب. المخرجات الغائبة ليست negative controls ناجحة. القواعد غير المنفذة في scanner تظل FN عند وجودها، ولا تسوّق كدعم أمني شامل.

**المعيار الرئيسي المثبت قبل التوليد: rule_id + رقم السطر الأصلي 1-based متطابقان تماماً.** تكرار prediction لا يضيف TP بل FP. مقارنة الأدوات تشمل قواعد scanner وRuff وTypeScript ذات الصلة فقط، لا مقارنة كل metric عددي كأنه finding.

| النظام | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| الأدوات الساكنة | 6 | 1 | 2 | 85.71% | 75% | 80% |
| المودل الأصلي، مع السطر الدقيق | 2 | 6 | 6 | 25% | 25% | 25% |

الـFP للأداة هو `eval` داخل تعليق TS؛ والـFN هما path traversal وprototype injection اللذان لا يغطيهما scanner الحالي. بقيت هذه النتائج ظاهرة، ولم يعدّل corpus أو scanner بعد المقارنة لرفع score.

تشخيص **إضافي لاحق** فقط، لا يحل محل المعيار الرئيسي: تجاهل السطر وقياس rule/category يعطي للمودل TP=7 وFP=1 وFN=1، وF1=87.5%. هذا يفصل فهم نوع المشكلة عن الهلوسة في رقم السطر؛ لا يسمى accuracy عامة ولا benchmark نهائياً. الـFP المتبقي تنبيه TypeScript `any` على Python سليم، والـFN import غير مستخدم.

التقرير النهائي: `section5-20261020/study/comparison-report-v2.json`. تقرير v1 محفوظ لكن بروتوكول اعتماد الإصلاحات فيه أضعف؛ **v2 هو المرجع النهائي**.

## 3. صحة الإصلاحات الوظيفية والأمنية

كل الكود الناتج شغّل داخل صور Docker الموجودة، عبر runner المشروع: no network، مستخدم غير root، root/workspace للقراءة فقط، CPU/RAM/PIDs/time limits، ودون host fallback. اختبارات مستقلة عن المودل تقارن behavior، لا مجرد اختفاء warning. الأمثلة الاصطناعية لا تتصل بجهات خارجية؛ probes الملفات محصورة في `/tmp` داخل الحاوية.

| الحالة | الأصل الضعيف | Reference | إصلاح المودل |
|---|---|---|---|
| Python eval لمدخل JSON | فشل assertion: تنفيذ المدخل | نجح | نجح |
| Python path traversal | فشل assertions: خروج من root | نجح | **مرفوض**: أعاد الكود غير المحمي |
| TypeScript eval | فشل assertion: side effect من تعبير JavaScript | نجح + typecheck | نجح + typecheck |
| TypeScript prototype injection | فشل assertion: صلاحية موروثة غير مسموحة | نجح + typecheck | نجح + typecheck |

- نجاح إصلاحات المودل: **3/4**، وليس اعتماد جميع مخرجاته. فشل المسارات محفوظ كما هو؛ لا تغيير يدوي لإظهاره ناجحاً.
- الحفاظ على العقود في negative controls: **4/4**.
- المراجع: **4/4** ناجحة؛ الأصناف الضعيفة الأربعة أظهرت assertion failures فعلية، لا أخطاء import أو بيئة.
- v2 يضيف symlink ثابتاً داخل root نحو ملف خارجه، مع nested file صحيح. هذا ليس ادعاء مقاومة symlink races المتزامنة.
- النجاح يتطلب العدد المتوقع للاختبارات المكتملة دون skip/xfailed/xpassed/fail، ومع typecheck لـTS؛ exit code=0 وحده لا يكفي.
- فحص سلبي فعلي رفض نموذجاً يصنع `os._exit(0)` قبل إكمال pytest، ورفض إصلاحاً يفحص `..` فقط لكنه يتجاوز عبر symlink؛ `study/approval-gates.json`.
- `study/completion-audit.json` تحقق من 12 رداً خاماً دون تغيير و20 execution bound (original/reference/model) ومطابقة source/test hashes والنتائج والأرقام؛ typechecks محفوظة أيضاً داخل execution reports.

## 4. تحقق البرمجيات والمراجعة

- **25** اختبار backend مركز ناجح: quality metrics، TypeScript، scorer، API/tools وsecurity consumer.
- **19** اختبار frontend مركز ناجح: العرض الفعلي وعميل API.
- `npm run build` نجح؛ تحذير bundle أكبر من 500 kB بقي معروفاً، ليس فشل بناء.
- Ruff للملفات الجديدة نجح.
- مراجعة مستقلة كشفت اعتماد exit code بلا تعداد اختبارات، إخفاء غياب أدوات القياس، خطأ tokenization في template literals، ونقص اختبار symlink. صُححت بأدلة RED→GREEN وفحوص Docker سلبية فعلية؛ لا إعادة توليد للمودل بعد تصحيح بروتوكول القبول.
- تصحيح audit قارئ stdout لرسائل Vitest ليقرأ stderr أيضاً: assertion الخام كان موجوداً في stderr، ولم نغير النتائج أو نعد تشغيل الأمثلة لإخفاء الفشل.
- لم نكرر suite المشروع الكاملة وفق طلب تقليل الاختبارات؛ هذه الأعداد لا تعني زوال failures قديمة خارج النطاق.

## 5. إعادة الفحص وحدود الاعتماد

بعد تشغيل المودل الأصلي على 127.0.0.1:8080 وتوفر صور Docker:

```powershell
./.venv-pipelines/Scripts/python.exe scripts/evaluate_section5_quality.py
./.venv-pipelines/Scripts/python.exe scripts/verify_section5_gates.py
./.venv-pipelines/Scripts/python.exe scripts/audit_section5_evidence.py
```

الدراسة قابلة للاستئناف: تعيد استخدام الردود المرتبطة بنفس payload وتعيد استخدام executions بنفس binding، لا تعيد sampling بصمت. الـaudit يعيد احتساب النقاط من المخرجات الأصلية ويفحص bindings والصور؛ ليس مجرد قراءة حقل passed. إعادة توليد دراسة مختلفة تتطلب output namespace جديداً محفوظاً، لا تعديل raw responses الحالية. provenance المودل سجلت أثناء تشغيله المحلي، ولا تعني أن server ما زال يعمل بعد إنهاء المهمة.

### قرارات وحدود باقية لا تمنع إتمام هذه الدراسة

- اخترنا عينة تطوير محدودة ومعلّمة، لا dataset سرّي مستقل ولا تقديراً إحصائياً على كل المشاريع. الكلفة إن عممت النتائج: ثقة مضللة؛ لذلك يُمنع تقديمها كأكوريسي نهائية.
- اخترنا MI خاصاً بـTS مع التصريح بالصيغة، لا رقم Radon مزعوماً. الكلفة إذا قورنت اللغات مباشرة: ترتيب غير صالح؛ لذلك المقارنة الرقمية العابرة للغات غير مدعومة.
- الثغرة غير المغطاة في scanner وإصلاح المودل الفاشل نتائج مرفوضة وليست أعمالاً مخفاة أو نتائج ناجحة. تطوير detectors وتحسين prompts قد يأتي لاحقاً بدراسة جديدة لا بتعديل هذه العينة.
- إصلاحات المودل ليست مقاومة لجميع الهجمات، كما أن stdout-based framework summaries ليست attestation ضد برنامج عدائي يتعمد تزوير التقارير. الاختبار السلبي هنا يكشف early termination العادي؛ sandbox يعزل التنفيذ ولا يثبت كل سلوك.
- لا اختبار جديد لإنشاء junction Windows داخل scanner نفسه؛ اختبار symlink الوظيفي هنا داخل Linux Docker. حدود race safety منفصلة عن هذا التقييم.
- لم نبدأ Git أو ننشر أو نغير البيئة الأمنية للنظام. المودل المحلي المشغّل لهذه الدراسة يوقف بعد فحص الأدلة؛ مخرجات التدريب السابقة محفوظة.

المراجع: [TypeScript Compiler API](https://github.com/microsoft/TypeScript/wiki/Using-the-Compiler-API)، [تعريف Radon للمقاييس](https://radon.readthedocs.io/en/latest/intro.html)، [عزل إعدادات Ruff](https://docs.astral.sh/ruff/configuration/).
