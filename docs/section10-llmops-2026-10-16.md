# المهمة 10 — LLMOps وقياس الموارد

## النتيجة والنطاق

تم ربط القياس بطلبات المنصة الفعلية، وليس بلوحة أرقام تجريبية فقط. لا يتطلب هذا العمل المودل المفايتيوني، ولم نغيّر جلسة Kaggle أو نطلق تدريب Qwen جديداً.

المخرجات الأساسية:

- `backend/app/observability.py`: مسارات مترابطة وقياس الطلب الكامل.
- `backend/app/inference.py`: زمن جولات التوليد والإكمال التلقائي.
- `backend/app/resource_metrics.py`: قياس الموارد والطاقة وحساب الكلفة المشروط بالمدخلات.
- `backend/app/experiment_manifest.py`: هوية الملفات الحقيقية والتوكنيزر والتكميم والإعدادات.
- `training/resource_probe.py`: مراقبة التدريب الفعلي، مع الحفاظ على نتيجة التدريب حتى عند تعطل كتابة التقرير.
- `frontend/src/EditorWorkspace.tsx`: عرض القياسات وحدودها في ملخص Metrics.

## معاني الأزمنة

`ttft_ms` وقت أول محتوى غير فارغ يصل من stream المودل، ويشمل فحص الميزانية والنقل. ليس prefill صافياً ولا زمن وصول إلى المتصفح.

`visible_ttft_ms` وقت أول delta آمنة بعد حجب الأسرار يصدرها API. فصلناه لأن الحجب قد يؤخر المحتوى المرئي. لا ندّعي قياس شبكة المتصفح.

`prefill_ms` و`decode_ms` مأخوذان فقط من timings التي يبلغها llama-server. إن لم يبلغها السيرفر فالقيمة null مع السبب، ولا نستنتجها من TTFT. سرعة decode = عدد predicted tokens / وقت decode. سرعة الإكمال على كامل الجولة مسجلة باسم مختلف، فلا تختلط بالأولى.

كل جولة إكمال تحفظ زمن budget وزمن round وسبب الانتهاء والتوكنات المعروفة. الزمن الكلي يشمل جميع الجولات. عند فشل الإكمال أو انقطاع stream تحفظ التوكنات التي أبلغها السيرفر، وتعلّم بقية الاستعمال غير المكتمل بدلاً من اختلاق صفر. الأسعار المعتمدة على توكنات ناقصة لا تنتج مجموعاً كاملاً.

التوجيه والأدوات والوكيل والطلب الكامل لها spans منفصلة. هذه spans متداخلة؛ **لا تجمع أزمنتها أو كلفتها معاً** لحساب الإجمالي. كلفة المهمة تعتمد root request مرة واحدة.

## الموارد والطاقة

psutil يقيس CPU وRSS للعملية والعمليات الفرعية، وعملية المودل عند ضبط PID موثوق. ذروة RSS هي أعلى عينة مرصودة وليست ضمان التقاط كل spike. CPU ليس ذاكرة؛ تعرض CPU utilization وRAM/RSS كقيم منفصلة في JSON. system RAM وCPU تخص الجهاز وقد تشمل برامج أخرى.

nvidia-smi يؤخذ بعينات محدودة المهلة لقياس GPU utilization وVRAM والطاقة. WDDM قد لا يتيح VRAM لكل عملية. القدرة تخص GPU كاملة وقد تشمل أحمالاً أخرى؛ لا تشمل CPU/RAM وباقي الجهاز. التكامل يستعمل فقط عينات متتالية صالحة، مع coverage لكل جهاز والفترات/الأجهزة الناقصة. القياس الجزئي لا يتحول إلى total كامل: يبقى measured subtotal فقط، بلا extrapolation.

هذا الجهاز لم يوفّر nvidia-smi/حساس طاقة صالحاً؛ التقرير يسجل عدم التوفر والسبب. بيانات الطاقة القديمة لا يمكن إعادة بنائها بأثر رجعي.

في التدريب نحفظ Torch peak allocated/reserved منذ reset قبل التدريب، إضافة إلى عينات الموارد. helper مدمج في worker الخاص بـDebugging، ونسخة notebook المحلية أعيد توليدها ذاتياً مع وحداته. لا يعد هذا تحديثاً للجلسة البعيدة الجارية. لاستعمال helper في برنامج تدريب آخر لفّ استدعاء التدريب الفعلي بـ`measure_training(output, torch_module=torch, metadata=...)`، وليس مرحلة تجهيز البيانات فقط.

## الأدلة الحقيقية

- `section10-live-runtime-2026-10-16.json`: تجربة GGUF الأصلية محلياً، stream وجولة إكمال من ثلاث مراحل ووكيل قرأ وثيقة فعلياً عبر MCP. تجربة diagnostic لا benchmark جودة.
- `section10-http-runtime-2026-10-16.json`: طلب HTTP/ASGI فعلي وstream مكتمل، root task وmanifest مرتبطان بنفس Trace ID. آخر فحص: model first content نحو 274 ms، أول delta آمنة نحو 1201 ms، prefill نحو 232 ms، decode نحو 8 tokens/s. الأرقام خاصة بهذه العينة والـcache والعتاد، وليست SLA أو مقارنة تفوق.
- `section10-existing-kaggle-training-2026-10-16.json`: استيراد للـJSON فقط من `forge-debugging-final.zip` الموجود مسبقاً؛ لا unpickle ولا تشغيل للأرشيف. تطابق binding وأكمل التدريب 48 خطوة خلال 2798.145 ثانية على جوج T4. peak allocated نحو 13.03 GiB لكل GPU وreserved نحو 14.16/14.03 GiB. الأرشيف وأعضاؤه موثقة بـSHA256؛ هذا يربط الدليل بالمصدر ولا يمثل تصديقاً مستقلاً للعتاد.
- `section10-training-cpu-diagnostic-2026-10-16.json`: اختبار helper على 20 خطوة CPU صناعية صغيرة، **ليس تدريب Qwen ولا بديلاً عن قياسات Kaggle**. CPU/RAM والطاقة التاريخية غير المسجلة في أرشيف Kaggle تبقى غير متاحة.

## هوية التجربة

الـGGUF المحلي موثق بالـSHA256 والحجم وheader، بما فيه tokenizer/chat-template hashes وQ4_K_M. manifest البيانات يبصم ملف البيانات الوصفي الفعلي؛ لا يحوله إلى إثبات جودة أو تدريب. system prompts تبصم دون تسجيل نصها. إعدادات inference عددية/منطقية allowlist فقط.

الربط بالسيرفر المحلي يفحص PID ووقت إنشائه وملف executable ووسيط model canonical ومسؤولية listener الخاص بـendpoint. مجرد اسم مودل أو digest من رد السيرفر لا يثبت أنه الملف المحلي. معلومات عتاد backend لا تقدم على أنها عتاد سيرفر بعيد. عند غياب الحقل تسجل null مع سبب محدد؛ لا نخترع نسخة prompt أو dataset أو quantization.

`scripts/start-forge.ps1` يمرر مسار المودل وPID إلى backend بعد الإقلاع. تشغيل backend يدوياً يستعمل متغيرات `FORGE_MODEL_PATH`, `FORGE_MODEL_SERVER_PID`, `FORGE_DATASET_MANIFEST` حسب الملفات الموجودة فعلياً. لا تحفظ أسراراً ضمن manifest.

## الكلفة والكهرباء

`FORGE_COST_CONFIG` هو JSON اختياري: currency، electricity_per_kwh، amortization_per_hour، cloud_per_hour، input_per_million_tokens، output_per_million_tokens. لا أسعار افتراضية. الصفر الصريح صالح؛ المفقود ليس صفراً. total يعني اكتمال **المكونات المصرح بها فقط**، وليس total cost of ownership.

المعادلات: electricity = kWh × السعر، compute = duration_hours × rate، tokens = known tokens / 1e6 × rate. تحفظ components والافتراضات وmissing_inputs وsubtotal ومجال الطاقة. لا تجمع سعر cloud شامل الكهرباء مع كهرباء محلية لنفس المورد إلا إذا قصدت كلفتين مستقلتين ووثّقتهما.

بحث الكهرباء بطلب المستخدم مسجل في `section10-electricity-reference-2026-10-16.json`. [ONEE](https://www.one.org.ma/FR/pages/interne.asp?esp=1&id1=3&id2=113&t2=1) تنشر شطوراً من 0.9010 إلى 1.5958 MAD/kWh لكن الصفحة تذكر TVA 18%؛ [AMDIE](https://www.amdie.gov.ma/fiscalite-ar/) تذكر سياق 20% لسنة 2026. لا نختار شطراً أو نعدل الأرقام آلياً: المزوّد وعقد المستخدم واستهلاكه الشهري غير معروفين. هذا مرجع وليس فاتورة مثبتة، ولا يمنع إتمام القياسات البرمجية.

ملف `outputs/section10-20261016/Forge-LLMOps-cost-budget.xlsx` مبني باستعمال مهارة Financial Budget المطلوبة. احتفظنا بالأوراق المرجعية الأربع مع عنوان واضح «not Forge actuals»، وأضفنا ورقة Forge منفصلة بالقياسات الحقيقية ومدخلات الكلفة الناقصة. الصيغ معاد حسابها، واختبار تغيير المدخلات الصناعي أعيد بعدها إلى القيم الفعلية. exporter أسقط chart/conditional formatting الأصليين؛ استرجعنا الأجزاء الأصلية مع namespaces المحفوظة، ثم أعدنا استيراد الملف النهائي وفحصه ورسم أوراقه. القالب الأصلي لم يتغير. لا ندعي فحصاً داخل Microsoft Excel الأصلي.

## التتبع والخصوصية

الملفات تحت `<workspace>/backend/runtime/telemetry/`: `trajectories.jsonl`, `inference.jsonl`, `tasks.jsonl`. GET لا ينشئ سجلات أو يغير المشروع. POST يحفظ root request حتى اكتمال stream؛ SDK subprocess يرث Trace ID وparent span موثوقين.

واجهات القراءة: `/api/metrics/summary`, `/api/metrics/trajectories?trace_id=...&limit=...`, `/api/metrics/tasks?limit=...`. القراءة محدودة tail/عدد أحداث؛ ليست قراءة سجل غير محدود. هذه الملفات append-only حالياً، لذا راقب حجمها وأرشفها وفق سياسة المشروع. لا تحفظ prompts أو الردود أو source أو payload الأدوات ضمن هذه المسارات، بل أسماء allowlist/حالات/أزمنة/بصمات. هذا ليس ادعاء تدقيق أمني شامل لكل سجلات التطبيق.

## التحقق والمراجعة

مراجعة مستقلة واحدة كشفت ثلاث ملاحظات Important: تعطل المراقبة قد يعطّل العمل، ضياع usage عند فشل الإكمال، وتسعير طاقة جزئية كمجموع كامل. أصلحت الثلاث باختبارات regression من RED إلى GREEN. حفظ حساب المهمة صار مستقلاً عن نجاح كتابة inference log. مؤجلتان صغيرتان موثقتان: تمييز requested/effective max_tokens لكل جولة في العرض، وإبراز تداخل inference/task costs بصورة أوضح؛ لا يؤثران على حساب root task الحالي.

آخر focused run بعد جميع الإصلاحات للمراقبة/الموارد/حماية التدريب/telemetry/readiness: 110 passed و4 skipped. Backend الكامل: 747 passed و6 skipped وفشلان سابقان متعلقان باستئناف notebook وتصنيف connection refusal؛ لا نقدم الاختبارات كلها كناجحة. Frontend: 66 passed وproduction build ناجح مع تحذير bundle يتجاوز 500 kB.

## إعادة الفحص بدون تدريب

شغّل pytest من `.venv-pipelines`، و`npm test` ثم `npm run build` داخل frontend. سكريبتا runtime يتطلبان llama-server محلياً والهوية الصحيحة؛ لا تطلقهما على جلسة Kaggle. `import_section10_training_evidence.py` و`verify_section10_budget.py` يقرآن الدليل المحلي ولا يدربان المودل. بناء notebook يعيد إنشاء الملف فقط، لا يشغله.

لبناء workbook: bundled Node يشغّل `tmp/section10-artifact/build-budget.mjs`، ثم bundled Python يشغّل `preserve_native.py` (يتطلب lxml)، ثم `verify-saved.mjs` و`scripts/verify_section10_budget.py`. ترتيب استعادة الأجزاء الأصلية ضروري؛ لا تسلّم ناتج exporter قبل الاستعادة والفحص.
