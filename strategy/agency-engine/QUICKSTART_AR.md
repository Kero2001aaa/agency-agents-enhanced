# التشغيل السريع — Agency Agents Enhanced

## ما الذي تحصل عليه؟

- نسخة ثابتة من مستودع Agency Agents عند commit `8ae6164602c95ca78828b148b9052460ee426885`.
- 283 Agent عبر 18 Division، مع حفظ ملفات التعليمات الأصلية دون تعديل.
- محرك Multi-Agent: تنفيذ متوازٍ للمتخصصين، مراجعة مستقلة، دورة Revision واحدة، ثم Director Synthesis.
- حفظ النتائج والأحداث في SQLite محليًا، أو Cloudflare D1 في النسخة السحابية.
- حد التشغيل السحابي: 5 Workers، و3 Reviewers، ودورة مراجعة واحدة، و40 Model Calls/يوم، و8,000 Neurons تقديرية/يوم. لا يوجد تحويل تلقائي إلى مزود مدفوع.

## الخيار 1 — تشغيل المحرك محليًا على Windows

استخرج ملف ZIP إلى مجلد مثل `C:\\Tools\\agency-agents-enhanced`، ثم افتح PowerShell داخل المجلد.

```powershell
py -3.12 -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-engine.txt
python -m pip install -e .
python scripts/verify-source-integrity.py
python -m unittest discover -s integrations/agency-engine/tests -v
python -m agency_engine registry summary --json
```

الاختبار التجريبي دون أي طلبات إنترنت أو تكلفة نموذج:

```powershell
python -m agency_engine run --request "Review a proposed API architecture" --worker backend-architect --worker software-architect --reviewer code-reviewer --reviewer reality-checker --director chief-of-staff --offline
```

**مهم:** خيار `--offline` يستعمل Demo Adapter حتميًا؛ هو لا يشغّل نموذج ذكاء اصطناعي ولا يمثل نتيجة حقيقية من الوكلاء.

لتشغيل المحرك المحلي باستدلال حقيقي، يجب أن تحدد بنفسك مزود API متوافقًا مع OpenAI وتضبط المتغيرات التالية في جلسة PowerShell. لا توجد مفاتيح افتراضية أو fallback:

```powershell
$env:AGENCY_MODEL_API_BASE = "https://YOUR_PROVIDER/v1"
$env:AGENCY_MODEL_NAME = "YOUR_MODEL_ID"
$env:AGENCY_MODEL_API_KEY = "YOUR_API_KEY"
python -m agency_engine run --request "Describe the project request" --worker backend-architect --worker software-architect --reviewer code-reviewer --reviewer reality-checker --director chief-of-staff
```

لا تضع المفاتيح في ملفات المشروع أو ترسلها في المحادثة. المحرك المحلي لا يستخدم Cloudflare Workers AI تلقائيًا؛ هذا المسار مخصص للنسخة السحابية أدناه.

## الخيار 2 — نشر MCP سحابي مجاني على Cloudflare

هذا المسار هو الذي يشغّل استدلال النموذج عبر Cloudflare Workers AI، مع D1 لحفظ المشاريع والأحداث.

### بيانات الربط المطلوبة

في GitHub افتح المستودع ثم **Settings → Secrets and variables → Actions** وأضف:

| النوع | الاسم | المحتوى |
|---|---|---|
| Repository Secret | `CLOUDFLARE_API_TOKEN` | Cloudflare API Token محدود بالصلاحيات اللازمة لـWorkers Scripts وD1 |
| Repository Variable | `CLOUDFLARE_ACCOUNT_ID` | Account ID لحساب Cloudflare |
| Repository Secret | `MCP_BEARER_TOKEN` | قيمة عشوائية قوية لا تقل عن 32 حرفًا |

أنشئ `MCP_BEARER_TOKEN` محليًا ولا ترسله في المحادثة:

```powershell
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$bytes = New-Object byte[] 48
$rng.GetBytes($bytes)
$MCP_TOKEN = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')
$MCP_TOKEN
```

انسخ القيمة التي ظهرت إلى GitHub Secret `MCP_BEARER_TOKEN` فقط.

يحتاج Cloudflare API Token إلى صلاحيات على الحساب المستهدف: **Workers Scripts Write** و**D1 Read + D1 Write**. لا تمنحه صلاحيات Account-wide غير لازمة، ولا تستخدم Global API Key.

### نشر الخدمة

1. تأكد أن PR #1 قد تم دمجه في `main` وأن جميع فحوص GitHub Actions ناجحة.
2. أضف القيم الثلاث أعلاه في GitHub.
3. افتح تبويب **Actions** في المستودع.
4. اختر **Deploy Agency Agents Enhanced MCP (Workers Free)**.
5. اضغط **Run workflow** وانتظر نجاح التنفيذ.
6. انسخ عنوان `workers.dev` الذي يطبعه Wrangler في سجل النشر.

العناوين بعد النشر:

- فحص الصحة: `https://YOUR-WORKER.workers.dev/health`
- MCP Streamable HTTP: `https://YOUR-WORKER.workers.dev/mcp`

لا تشارك `MCP_BEARER_TOKEN` مع أي شخص. خادم MCP يرفض أي طلب `/mcp` بدون Bearer Token صحيح.

## اختيار فريق متعدد الوكلاء

الأداة `start_agency_run` تستقبل:

- `request`: وصف المشروع المطلوب.
- `worker_slugs`: من 1 إلى 5 متخصصين يعملون بالتوازي.
- `reviewer_slugs`: من 1 إلى 3 مراجعين مستقلين، ويجب ألا يكونوا ضمن قائمة Workers.
- `director_slug`: وكيل المدير الذي يصيغ الناتج النهائي.
- `max_review_cycles`: صفر أو واحد فقط في ملف الاستخدام المجاني.

فريق ابتدائي صالح ومختبر من ناحية أسماء الوكلاء:

```json
{
  "request": "راجع تصميم API للمشروع، اقترح بنية قابلة للتوسع، اذكر المخاطر والاختبارات والقرارات غير المحسومة.",
  "worker_slugs": ["backend-architect", "software-architect", "frontend-developer"],
  "reviewer_slugs": ["code-reviewer", "reality-checker"],
  "director_slug": "chief-of-staff",
  "max_review_cycles": 1
}
```

المراحل: Workers بالتوازي → Reviewers بالتوازي → Revision للمتخصصين إذا ظهرت ملاحظات → Director Synthesis. إذا لم يقبل المراجعون بعد دورة المراجعة المحددة، يفشل التشغيل بدل تقديم إجماع مزيف.

## أدوات MCP المتاحة

| الأداة | الوظيفة |
|---|---|
| `search_agents` | البحث في كتالوج الـ283 Agent |
| `get_agent` | قراءة بيانات Agent وتعليماته الأصلية اختياريًا |
| `start_agency_run` | بدء فريق العمل المتوازي مع المراجعة والتجميع |
| `get_agency_run` | استرجاع حالة التشغيل والنتيجة |
| `list_agency_run_events` | عرض الأحداث المسجلة بالترتيب |

## تشغيله داخل ChatGPT الحالي

بحسب صفحة OpenAI الحالية، توصيل MCP مخصص داخل ChatGPT متاح لخطط Business وEnterprise/Edu، وليس لخطة Free الشخصية. كذلك لا يمكن للحساب الشخصي Free إنشاء GPT جديد مع Actions كحل بديل. نشر Worker على Cloudflare لا يغيّر هذه الصلاحية. لذلك يمكنك تشغيله من عميل MCP متوافق بعد النشر، لكن استدعاءه كأداة مباشرة داخل هذه المحادثة يتطلب خطة/Workspace يتيح Custom MCP.

## ما لم يتم تنفيذه تلقائيًا

- لم يتم نشر Worker على حساب Cloudflare؛ لا توجد بيانات اعتماد أو حساب Cloudflare متصل حتى الآن.
- لا يوجد رابط `workers.dev` حي قبل تشغيل Workflow النشر.
- لا يمكن إجراء اختبار حي للنموذج أو D1 قبل النشر.
- حزمة ZIP لا تحتوي أي API key أو Bearer Token أو أسرار.
