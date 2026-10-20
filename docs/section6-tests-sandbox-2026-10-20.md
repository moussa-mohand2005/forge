# المرحلة 6 — الاختبارات المولّدة وSandbox

## نطاق العمل

المتطلبات الخمسة المرجعية هي القسم 6 من `checklist_llm_software_engineering_project_ar.md`: الأنواع الأربعة، فحص قوة الاختبارات، مقاييس التنفيذ والتغطية، صور Python/Node على Linux، وفحص العزل والتنظيف فعلياً. لا تدريب ولا تغيير جلسة Kaggle. النموذج المستعمل في التوليد هو GGUF الأصلي، لا نموذج مفايتيوني.

المخرجات محفوظة تحت `docs/section6-20261017/` لأن التوليد الأول وفحص العزل كانا يوم 17/10؛ استؤنف استكمال التقييم يوم 20/10. لم نحذف المحاولات الفاشلة أو نستبدلها يدوياً باختبارات ناجحة.

## مسار التنفيذ

`/api/tests/generate` يختار pytest لملفات Python وVitest لملفات JS/TS، ويستعمل JSON schema لمنع إخراج Python triple-quotes داخل JSON غير صالح. الواجهة تختار امتداد الاختبار والـrunner المناسبين عند التنفيذ وإعادة التنفيذ بعد تعديل موافَق عليه.

`/api/tests/validate` يتطلب موافقة قبل إنشاء أي ملف مؤقت، ويشغّل Docker حصراً. لا fallback للتنفيذ على الجهاز. الملف حصري ومؤقت، ويُحذف بعد انتهاء التنفيذ/التنظيف. مسار Python مع coverage يحدد ملف الاختبار صراحة؛ لا يشغّل جميع اختبارات المشروع بالخطأ.

Windows يثبت هوية المجلدات بواسطة handles تمنع المشاركة بالكتابة/الحذف خلال إنشاء الملف واستعماله وإزالته. اختُبر تبديل parent بـjunction أثناء الإنشاء وفشل الهجوم بعد الإصلاح. POSIX يستعمل directory descriptors وO_NOFOLLOW. هذا ليس حماية من اختراق كامل لحساب المستخدم أو نظام التشغيل.

الـrunner القديم `/api/sandbox/run` ما زال مساراً محلياً للمشروعات الموثوقة؛ ليس هو مسار الاختبارات المولّدة المعزول.

أداة `sandbox.run` التي تستعملها الواجهة والوكلاء وMCP تحولت أيضاً إلى Docker الإجباري. موافقة الـhost تُمرر صراحةً ولا تُستنتج من payload المودل. فحص regression أثبت رفض التنفيذ عند غياب Docker، وفحص حي عبر `/api/tools/call` شغّل أمر version داخل الحاوية ثم أثبت إزالتها (`tool-boundary-report.json`). لا fallback محلي عبر هذه الأداة.

## ضوابط Docker المثبتة

- Linux engine؛ صور pytest/pytest-cov/FastAPI/httpx وNode/Vitest/TypeScript، مع `@types/node` لفحص TypeScript. تنزيل الاعتماديات في build الموثوق فقط؛ `--pull=never` أثناء التنفيذ.
- UID/GID 65534، بلا capabilities، مع no-new-privileges، وnetwork=none. اختبارات API تستعمل loopback أو ASGI الحقيقيين، لا الإنترنت ولا HTTP mocks.
- root/workspace للقراءة فقط. `/tmp` بمقدار 64 MiB وNode config cache بمقدار 32 MiB، كلاهما tmpfs خاص بكل حاوية، nosuid/noexec. cache الأخيرة أصلحت فشل Vite على root readonly؛ لم نفتح workspace للكتابة.
- CPU=1 وRAM=256 MiB في فحوص الضغط الحية؛ pids=128 وswap=0. حدود API الافتراضية 1 GiB RAM و1 CPU قابلة للخفض/الزيادة ضمن القيود المصرح بها.
- stdout/stderr يشتركان في حد capture؛ تجاوز الحد يوقف التنفيذ. تُزال الحاوية المسماة الخاصة بالطلب بعد CLI failure أيضاً، وعند المهلة والإلغاء. الإلغاء المتكرر ينتظر اكتمال worker قبل إزالة ملف الاختبار.

الدليل الحي `isolation-report.json`: ست حالات نجحت: الشبكة، uid/capabilities/privilege، readonly والسر التجريبي، cgroups وCPU throttling، قتل عملية تتجاوز الذاكرة، وحد العمليات مع تنظيف الأبناء. إضافة إلى مسارات failure وtimeout وoutput-limit وcancellation. سجل inspect يحفظ الضوابط الفعلية أثناء عمل الحاوية، و`remaining_owned=[]` وعدم تغيير marker في workspace. لا حاويات غير مرتبطة حُذفت.

حد القياس: هذه فحوص محدودة ومعروفة، وليست برهان مقاومة لجميع container escapes. ملاحظة المراجعة الصغيرة المؤجلة: boolean gate في verifier لا يقارن جميع حقول inspect؛ الدليل الحالي يتضمن القيم الصحيحة ويجب قراءته مع نتائج الفحوص الستة، لا استعمال نجاح gate وحده كضمان لأي إصدار لاحق.

## تقييم جودة الاختبارات

`evaluation/section6/cases.json` يحدد ثمانية مشروعات صغيرة: clamp، Catalog/checkout، HTTP double، وslug regression، في Python وTypeScript. أربعة أنواع × لغتين. كل حالة تحتوي عقداً واضحاً ونسخة صحيحة وخطأ معروفاً وmutation منفصلة.

المخرجات الأصلية للمودل، الطلب الفعلي، بصمة المصدر وإصدار المودل/التوكنيزر/التكميم محفوظة في `generation.json` و`raw-completion.json`. `failed-attempts.jsonl` و`generation-attempts.jsonl` و`initial-quality-report.json` تحتفظ بالرفض السابق ومحاولات التصحيح حيث توجد. هذه أمثلة تطوير وليست held-out Test، وأي repair لا يُقدم كدقة single-shot.

الاختبارات نفسها تُشغَّل على buggy ثم fixed ثم mutant، بلا تغيير assertions يدوياً. القبول يتطلب نجاح fixed مع اختبارات مجمعة وتغطية، وفشل assertion حقيقي على النسختين الأخريين، واستدعاء التنفيذ الحقيقي، وعدم وجود mocks، ونجاح typecheck للـTypeScript. تغطية import وحدها أو فحص النصوص لا يكفي. Python profiling وV8 function coverage يسجلان الاستدعاءات؛ structured exception reports يميزان AssertionError عن NameError/TypeError وأخطاء collection/dependencies. توجد regression checks للمثالين اللذين كشفتهما المراجعة.

أخطاء الجولات الأولى لم تُحسب نجاحاً: Python integration نسي import pytest؛ TypeScript integration أخطأ في tuple typing؛ TypeScript API استعمل port=0 ولم يمرر port الذي خصصه السيرفر. نقص `@types/node` وفشل Vite cache صُنّفا كأخطاء بيئة منفصلة وأُصلحا، لا كعيوب في النموذج.

النتائج النهائية والمقاييس الدقيقة تؤخذ من `generated-test-report.json`؛ ملف `initial-evaluation-report.json` يحفظ الجولة الأولى. عند إعادة استعمال فحص ناجح تُراجع مطابقة ملفات المصدر والاختبار وتُحفظ هوية صورة التنفيذ، وتوثق هوية صورة فحص الأنواع منفصلة إذا تغيرت الاعتماديات.

### النتيجة النهائية

التقييم **مكتمل للعينات الثماني**: **7 مقبولة، 1 مرفوضة**. كل نوع من الأنواع الأربعة لديه أمثلة مقبولة باستدعاءات حقيقية، وفشل assertion على buggy/mutant ونجاح على fixed. statements coverage=100% في الحالات السبع المقبولة؛ لا نعممها على المشروع أو المودل. TypeScript typecheck نجح في 3/4. الحالة المرفوضة `typescript-api-double` ما زالت تستعمل port=0 وتمرير معاملات غير متوافقة، فلا تعمل ولا تُعتمد؛ لا coverage JSON لها. هذه نتيجة جودة سلبية موثقة، وليست فحصاً ناقصاً نخفيه.

قبول كل مخرجات المودل ليس شرط اكتمال دراسة التحقق: المطلوب إثبات الفحص والعزل وقياس النجاح والفشل، مع منع اعتبار الحالة الخاطئة سليمة. لذلك يبقى quality gate صارماً ويُرجع رفضاً إذا طلبنا اعتماد جميع المرشحين؛ **لم نغيّره ليصير أخضر**. اكتمال المرحلة يعني اكتمال تنفيذ التقييم والضوابط، وليس جودة نموذج 100% أو إنجاز benchmark المهمة 11.

استُعملت محاولتا repair ناجحتان لحالتي Integration. مثال TypeScript API لم يتحسن؛ طلبه بلغ مهلة النقل ثم أعيد بنفس المحتوى بمهلة evaluator محلية أطول وظل خاطئاً. كلتا المحاولتين محفوظتان. توقفنا عن تكرار التوليد بدلاً من زيادة الكلفة أو تحرير الاختبار يدوياً. لا تُقرأ نسبة 7/8 كدقة single-shot؛ القبول الأول بعد إصلاح البيئة كان 5/8.

أُصلح تصنيف `pytest.raises` أيضاً: غياب الاستثناء المتوقع ينتج outcome باسم `Failed: DID NOT RAISE`، وهو فشل assertion من إطار الاختبار، وليس RuntimeError من التطبيق. regression بثلاث حالات أثبت التمييز؛ أعيد تحليل الـstdout والـJSON المحفوظين فقط، دون إعادة تشغيل الاختبارات لتغيير درجتها.

## فحص API الحقيقي

`api-validation-report.json` يحتوي طلبين فعليين عبر FastAPI وDocker، لـPython وTypeScript مع coverage. كلاهما نجح، المصدر لم يتغير والملفات المؤقتة أزيلت. وُضع اختبار unrelated يفشل عمداً للتأكد أنه لا يُجمع بدلاً من الملف المحدد. هذا دليل تكامل المنصة، وليس بديل تقييم الحالات الثماني.

## التحقق المحدود وإعادة التشغيل

بعد طلب المستخدم تقليل الاختبارات، لم نكرر full suite أو فحوص العزل الناجحة: تحقق مركّز واحد شمل ملفات generated_tests/docker_sandbox/container_process/section6_evaluation: **29 passed**. المراجعة المستقلة السابقة كشفت ست ملاحظات Important، وكلها عولجت بفحوص RED→GREEN. بقيت الملاحظة الصغيرة في verifier موثقة أعلاه.

بعد ذلك شغلت فقط ملف classifier (3 passed) وفحص منع host fallback للأداة (1 passed) بعد إصلاحيهما. بناء الواجهة النهائي يوم 20/10 نجح، مع تحذير حجم bundle السابق. لم نعد تشغيل السويت الكبيرة. بقي Docker جاهزاً، وأوقفنا فقط سيرفر المودل المؤقت المملوك لهذه المهمة بعد انتهاء التوليد.

آخر full suite سابق في هذه المرحلة: 756 passed و6 skipped وفشلان سابقان: `test_relaunch_selects_saved_step_and_passes_allocator_to_fresh_workers` و`test_connection_refusal_records_transport_error`. لا ندعي نجاح suite كلها بعد الإصلاحات الجديدة. الواجهة كان لها 66 اختباراً ناجحاً، ثم اختباران للـrunner/default filename نجحا؛ التحقق من build النهائي مذكور في سجل التقدم.

لإعادة التجربة استعمل Python المشروع المهيأ (`.venv-pipelines/Scripts/python.exe`) عند استدعاء API لأنه يتضمن MCP؛ Python النظام يكفي evaluator لكنه قد لا يتضمن MCP. ابن الصور بواسطة `scripts/build-sandbox-images.ps1`. شغّل `evaluate_section6_tests.py --resume-verified` لا تعِد التوليد ما دامت `generation.json` مطابقة. `--typecheck-only` يعيد فحص الأنواع فقط، و`--repair-failed --generate-only --resume-verified` يتيح محاولة repair واحدة موثقة للحالات المرفوضة؛ يحتاج مودلاً محلياً جاهزاً.

## المراجع التقنية

[Docker runtime controls](https://docs.docker.com/engine/containers/run/) و[resource constraints](https://docs.docker.com/engine/containers/resource_constraints/) لحدود CPU/RAM/swap، و[llama.cpp schema output](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) للتوليد المنظم. هذه المراجع لا تعوض الأدلة الحية المحفوظة.
