> Final update 2026-11-17: section4 closed within its resource allowance. See [current comparison](section4-quantization-2026-11-17.md) and [closure audit](section4-closure-audit-2026-11-17.md). Earlier pending/storage statements below are historical. FP16 was downloaded, hash-verified and loaded; generation was stopped under recorded memory pressure, so its quality/throughput remain unmeasured.

> Update 2026-11-17: historical report. Weight comparison has advanced to verified Q4/Q8 artifacts and Docker evaluation; see [current quantization report](section4-quantization-2026-11-17.md). Historical storage constraints below no longer describe current free space. FP16 remains pending.

# المرحلة 4 — تحسين الأداء والتوكن

**الحالة: أُنجزت6 من8 نقاط المرحلة؛ المقارنة بين ضغط الأوزان باقية.** لا تدريب، ولا تعديل لأوزان المودل، ولا تغيير لإعدادات المنتج بناءً على عينة صغيرة. المودل الأصلي Qwen2.5-Coder-7B-Instruct Q4_K_M، 4,683,073,536 bytes. العتاد i5-8350U / 4 cores / 8 threads، RAM=17,005,649,920 bytes، Intel UHD 620، دون CUDA GPU محلية.

## الأدلة والأوامر

المصادر الخام في `section4-20261022/`، والمدخلات المثبتة في `../evaluation/section4/cases.json` و`selection-cases.json`.

- CPU/attention: `llama-bench -p 32 -n 16 -r 2 -t 4,8 -fa off,on -ngl 0 -o json`، مع مسار المودل المحلي الصريح.
- KV native: `llama-bench -p 128 -n 16 -d 256 -r 2 -t 8 -fa on -ctk f16,q8_0 -ctv f16 -ngl 0 -o json`.
- HTTP: `scripts/measure_section4.py --mode context|prompt|load|queue|long --model MODEL --pid PID --output NEW_DIR`، نفس endpoint المحلي 8084. مجلد المخرجات جديد حصراً، لا استبدال للنتائج السابقة. inference settings داخل كل request محفوظ.
- اختيار الأداة: `scripts/measure_section4_selection.py --model MODEL --pid PID --output NEW_DIR`؛ تستدعي choose_workspace_action الفعلية في process منفصل دون تطبيق proposals.
- التحقق الوظيفي: `scripts/verify_section4_functional.py --inputs docs/section4-20261022/prompt-f16 --output NEW_DIR`؛ لا تشغيل للكود المولّد على host.

هذه دراسات تطوير صغيرة، لا benchmark نهائي، ولا accuracy عامة. معظمها دافئ بعد تحميل المودل؛ تشغيل التطبيق البارد/المتصفح ليس ضمن TTFT المقاسة.

## 1. Threads وefficient attention

Native averages بالتوكن/ثانية، تكراران لكل سطر:

| threads / Flash Attention | prefill | decode |
|---|---:|---:|
| 4 / off | 10.08 | 3.88 |
| 8 / off | 16.19 | 4.20 |
| 4 / on | 12.26 | 3.71 |
| 8 / on | 12.20 | 4.48 |

Flash Attention مدعومة فعلياً على CPU في runtime المحلي b10999، لكن لا فائز شامل: إعداد decode الأعلى ليس إعداد prefill الأعلى. 32 prompt tokens صغيرة جداً لاستنتاج سلوك سياق طويل. التشتت محفوظ في JSON؛ لا ادعاء تسريع مضمون.

## 2. KV cache: ضغط مستقل عن الأوزان

نفس المودل Q4 ونفس إعدادات 4096 إجمالي context وجوج slots (2048 لكل slot). سجلات التخصيص الفعلية:

- f16 K + f16 V: **224.00 MiB**، K=112 وV=112، في `server-f16-allocation.stderr.log`.
- q8_0 K + f16 V: **171.50 MiB**، K=59.5 وV=112، في `server-q8k.stderr.log`.
- الفرق **52.5 MiB، أي 23.44% من KV buffer فقط**، ليس من RAM الجهاز ولا من حجم الأوزان. لا ينقص عدد بارامترات المودل.

Native depth=256: f16 يعطي prefill=9.67±2.93 وdecode=3.76±0.29، بينما q8 K يعطي 13.55±1.75 و3.13±0.80. مكسب prefill هنا مع تراجع decode وتشتت كبير؛ لا اعتماد افتراضي لـq8.

تجربة `context-q8k` الأولى كانت verbose خلاف f16؛ محفوظة كتجربة تشخيصية ولا تستعمل لإثبات أثر سببي على latency. التكرار الهادئ اكتمل في `context-q8k-quiet`: full=27.13/26.94s وreduced=7.48/6.79s، بنفس الأجوبة الخاطئة/الصحيحة السابقة. كل الطلبات الأربعة موثّقة بـusage_complete=true وfinish_reason=stop. مقارنة f16 السابقة لا تثبت تسريعاً عاماً لـq8؛ العينة صغيرة والضغط الحراري/الذاكرة غير معزول بالكامل. total process RSS محفوظ بمراقبة كل طلب، لكنه يتأثر بصفحات الأوزان وضغط الذاكرة، فلا نقدّم فرق RSS وحده كحجم KV.

## 3. السياق والتوكن

حالة ثابتة واحدة بتكرارين وترتيب معكوس، نفس الكود المهم حرفياً. full يضيف ملفات health غير مرتبطة؛ expected=3×11+7=40.

- full: 392 input tokens، جواب 44 مرتين (خاطئ)، زمن 27.89 و29.14s.
- reduced: 80 input tokens، جواب 40 مرتين، زمن 5.97 و6.30s.
- نفس 3 output tokens؛ إذن فرق هذه الحالة ليس اختصار الجواب. لا حذف صامت ولا استعمال targets كسياق ولا تغيير للمعلومة المهمة.

هذه نتيجة حالة واحدة، لا تثبت أمان حذف سياق عشوائي ولا دقة عامة. `context-f16/provenance.json` أبقى الربط unverified لأن أداة manifest فحصت المنفذ الافتراضي بدلاً من CLI؛ لا نخفي ذلك. قياس long وما بعده أثبت matched_local_process، ثم أُصلح ربط CLI في الأداة مع RED→GREEN؛ لم تُعدّل الأدلة القديمة.

## 4. تحسين صياغة الطلب والجودة

أربع إجابات clamp (standard/optimized × تكرارين) **اجتازت كل منها 14 اختباراً فعلياً داخل Docker**، مع مرجع صحيح اجتاز14 وnegative control فشل (stdout النهائي: 9 failed/5 passed). يبقى test_summary التاريخي للـrunner يسجل failed=10 بسبب parser قديم؛ لا نستعمل هذا العدد كحقيقة، والرفض مثبت بـexit1 وstdout الخام. لم نغيّر parser ضمن هذه التجربة.

- clamp: standard=59 input/43 output tokens وزمن13.71 و14.74s؛ optimized=55/43 وزمن14.87 و13.52s. لا فرق سرعة حاسم.
- Review: standard=44 input/219 output وزمن60.98 و58.73s؛ optimized=59/54 وزمن20.01 و23.98s. التوجيه لجواب مختصر خفّض output tokens؛ لا نقدمه كتسريع لمحرك الحساب.
- المراجعة الأولية وجدت مضمون التصحيح صحيحاً في الأربع. optimized خالف حد الجملتين بإعطاء ثلاث جمل؛ ليس امتثالاً كاملاً. المراجعة الأولية غير عمياء؛ رأي المراجع المستقل مازال مطلوباً.

Docker: network none، non-root، workspace/root read-only، cap-drop ALL، no-new-privileges، 256MiB، CPU1، مهلة40s، بلا تنزيل صور. المصدر والاختبارات مربوطان بـSHA256. فحص sandbox لا يثبت صحة كل الأكواد المستقبلية.

## 5. Concurrency وqueue والفشل

نفس الطلبين و38 output tokens لكل workload:

| الوضع | الجولة الأولى | الجولة الثانية |
|---|---:|---:|
| sequential | 13.79s | 21.68s |
| concurrent ×2 | 11.74s | 12.96s |

كل الثمانية اكتملت؛ TTFT/latency/resources لكل طلب محفوظة. throughput مجموع output tokens على wall-clock للحمولة، لا مجموع أزمنة المستخدمين. ثلاثة طلبات على جوج slots اكتملت في15.23s، ومقياس requests_deferred أثبت queue فعلية. لا تعميم على حمل إنتاجي أو عدد مستخدمين كبير.

الأرقام السابقة exploratory. بعد إصلاح التحقق من usage أُعيد القياس في `load-f16-accounted` و`queue-f16-accounted`: serial=13.54/15.60s، concurrent=13.26/12.98s لنفس38 output tokens. جميع الطلبات الثمانية usage_complete=true. ثلاثة طلبات queue اكتملت في14.20s، maximum processing=2 وdeferred=1، وكلها usage_complete=true؛ الدليل المجمع `accounting-audit.json`. هذه هي الحمولة المعتمدة للتقرير النهائي، لا تقديرات metadata ناقصة.

طلب15025 input tokens رُفض قبل generation في190ms؛ لا تقطيع للمصدر ولا fallback يختلق جواباً. ضغط RAM وصل في أحد samples إلى نحو16.5GB من17GB، لذلك لا نوصي بزيادة parallel slots تلقائياً؛ الصفحات/التطبيقات الأخرى والتسخين عوامل تشتت مهمة.

## 6. كلفة اختيار الأداة

اختبار choose_workspace_action فعلياً، للشرح والإنشاء بالدارجة وشرح اقتباس، مرتين. الأصل6/6 والمرشح6/6 صحيحة في هذه العينة؛ لا كتابة ملفات. متوسط latency الأصل18.90s والمرشح19.79s.

الأصل: 2300 input/275 output tokens؛ المرشح:1676/281. التوكن قلّ لكن الزمن لم يتحسن، لذلك **لم نبدّل instruction المنتج**. لا keyword routing ولا ادعاء فهم مثالي للدارجة.

حقل metrics في ملفات الحالات null لأن telemetry استهلكه عند التسجيل؛ صُدّرت12 سجلاً بعد تأكيد PID إلى `selection-f16/telemetry-recovery.json`، والتجميع حسب system prompt hash. TTFT غير متاحة لاختيار nonstream، وليست صفراً. لا ننسب بيانات telemetry إلى حالات متزامنة عن طريق الترتيب؛ هذه الاستدعاءات12 كانت تسلسلية.

## 7. الردود الطويلة والإكمال التلقائي

Smoke الجملة نجح بجولة إضافية. اختبار الأعداد1..120 نجح تماماً، بلا missing/repeated، بجوج إكمالات تلقائية، TTFT4.987s وزمن125.418s. usage والأحداث الخام محفوظة في long-f16. حالة تطوير واحدة فقط؛ حدود المنتج4 جولات وميزانية مجمعة مازالت قائمة، ولا ضمان أن أي جواب طويل سيكتمل.

بعد إصلاح التسجيل أُعيدت نفس الحالة في `long-f16-accounted`: اكتملت بلا حذف أو تكرار، بجوج إكمالات، TTFT4.242s وزمن129.561s، مع usage_complete=true. أسباب توقف الجولات محفوظة مباشرة في metrics: length ثم length ثم stop. هذا372 output tokens موزعة على3 جولات؛ لا نقدمه كاختبار أجوبة تتجاوز2048 token أو كملف برمجي كبير. الاختبارات الموجهة تشمل كذلك فشل جولة لاحقة وحفظ known partial usage دون عدّه نجاحاً أو throughput كاملاً.

## 8. مستويات ضغط الأوزان: غير مقاسة بعد

الموجود فقط Q4_K_M. فحصنا metadata المستودع الرسمي [Qwen GGUF](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF) بلا تحميل الأوزان: SHA256 نسخة Q4 يطابق الملف المحلي تماماً، والمستودع يوفر Q8_0=8,098,525,184 bytes وFP16=15,237,853,184 bytes. الـrevision وبصمات كل ملف محفوظة في `quant-resource-preflight.json` و`official-quant-artifacts.json`؛ لم نعد نعتبر غياب مصدر متوافق مانعاً مجهولاً.

مساحة القرص الحرة نحو11.8GB، وRAM16GB؛ FP16 وحدها أكبر من المساحة الحرة فلا يمكن تنزيلها هنا مع الحفاظ على الملفات الموجودة. Q8 تناسب مساحة الملف وحدها، لكن تنزيلها يترك نحو3.7GB فقط على قرص النظام مع paging وضغط RAM؛ **لا نقول إنها مستحيلة**. نحتاج هامش قرص/ذاكرة آمناً أو مساراً آخر قبل هذه المقارنة، ولا نمسح بيانات المستخدم أو نغلق تطبيقاته لتوفيرهما تلقائياً.

لا نستخرج FP16 أو Q8 من Q4 ونقدمهما كنسخ أصلية، ولا نختلق جودة/ذاكرة/سرعة لملفات لم تُشغّل. مقارنة أوزان FP16/INT8/INT4 مازالت ناقصة؛ هذا القيد لا تمنعه fine-tuning وإنما الموارد والـartifacts.

## التحقق والحدود

33 اختباراً موجهاً نجحت بعد إصلاح ملاحظات المراجعة (أداة القياس، auto_continuation، token_budget، quality_evaluation) وRuff نجح للملفات الجديدة. لم تُشغّل suite المشروع كاملة، ولم نغيّر كود المنتج أو ندفع Git أو نمسح بيانات. ملفات الأدلة خام، بما فيها الأجوبة الخاطئة والـnegative control والقياسات غير المتاحة.

## مراجعة مستقلة وملاحظات قبل الإغلاق

Godel راجع الكود والأدلة مستقلاً؛ لم يجد Critical، وحدد نقصين Important في أداة القياس: completeness حساب التوكن، وحفظ finish reasons والـusage الجزئي. أضيفت4 حالات regression فشلت أولاً ثم نجحت؛ الأداة الآن تحفظ metrics لكل جولة حتى عند الفشل، ولا تعطي throughput رقمي بلا usage_complete=true. ملفات load/queue/long الأقدم لا نضيف إليها flags بأثر رجعي؛ إعادة القياس أو دليل إضافي متحقق مطلوب قبل اعتمادها النهائي.

المراجع الأول شاهد rubric السابقة، فلم تُقدّم مراجعته كعمياء. Popper في سياق جديد قيّم النصين الفريدين A/B دون أسماء أو variants أو timings أو درجات سابقة: استوفيا الشروط الدلالية الثلاثة. التفاصيل والحدود في `section4-20261022/blind-review.json`. يبقى إخفاق حد الجملتين مسجلاً منفصلاً.

التكرار الهادئ لـq8 وأدلة usage/rounds الجديدة للتحميل والرد الطويل اكتملت وفُحصت. سيرفرات التجارب أوقفت بعد التحقق من هويتها؛ Docker أعيد لحالته المتوقفة التي وُجد عليها قبل التجربة، بلا حاويات باقية من الاختبارات. المتبقي نقطتا FP16/INT8/INT4 وtrade-offs بين ضغط الأوزان. سُئل المستخدم عن قرص/SSD آخر به30GB فارغة؛ لا نعلن المرحلة مكتملة، ولا نحذف البيانات أو نحمل ملفات كبيرة على قرص النظام ذي الهامش الضيق تلقائياً.
