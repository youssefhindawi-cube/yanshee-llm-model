# -*- coding: utf-8 -*-
"""The 17 rows of the 712 first dialogue (7 Dec 2026, Q_First_Dialogue_712_Final_17.pdf) in both brains: every scripted
question reaches its row in the exact stage wording, in paraphrases and in recogniser-style distortions; the answers are the
script verbatim once the gesture markers and pauses are stripped; the markers are ones q_gestures.parse_cell accepts; the
existing rows keep their own questions and room chatter still falls back. No robot, no TV.
Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q tests/test_brain_dialogue.py"""
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import q_gestures  # noqa: E402
import q_yanshee as q  # noqa: E402

PICTURED = (2, 3, 6, 7, 9, 13, 16)      # 712 rows whose TV shows the director's picture (tv_media/dialogue/)

AR_MD = os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md")
EN_MD = os.path.join(ROOT, "Q_Brain_Brief_Yanshee.md")
GESTURE = re.compile(r"\[\[\s*gesture\s*:\s*([^\]]+?)\s*\]\]")
PAUSE = u"⏸"
TITLES = ["712 Q%02d" % i for i in range(1, 18)]
FUNNY = {5, 6, 9, 10, 11, 12, 13, 14, 15, 16}      # Egyptian, delivered seriously, a pause before the punchline

# ---------------------------------------------------------------- the script (pages 1-7 of the PDF), as Q must say it
# The only departures from the printed text are what the voice needs: "Q" is written كيو, "د. أشرف" is written دكتور أشرف,
# the Eastern digits ٣٥ are written 35. Bullets of Q03 are read as sentences.
QUESTIONS = [
    u"Q، ممكن تعرفنا بنفسك وتقول لنا أنت مين؟",
    u"هل أنت جاي علشان تحل محل المعماريين والمهندسين في كيوب؟",
    u"من وجهة نظرك، إيه هو المشروع المعماري الناجح؟",
    u"شايف كيوب في نهاية 2027 هتكون فين؟",
    u"أنت بتشتغل ٢٤ ساعة، مش ناوي تطلب مرتب؟",
    u"ممكن في يوم من الأيام تاخد مكان د. أشرف في كيوب؟",
    u"د. أشرف عايزك تتخرج من الجامعة في شهر أبريل 2027... تقدر؟",
    u"يا Q، التطور في الذكاء الاصطناعي سريع جداً، وبشكل شبه يومي... هتقدر تواكب التطور ده، ولا عندك طموح إنك تسبقه؟",
    u"أنت عندك كام سنة يا Q؟",
    u"إيه أصعب حاجة اتعلمتها في كيوب؟",
    u"تفتكر تستحق جايزة مع فريق كيوب النهارده؟",
    u"تقدر تعمل مشروع معماري في خمس دقايق؟",
    u"إيه أكتر حاجة نفسك تغيرها في كيوب؟",
    u"مين أكتر واحد بيشتغل في كيوب؟",
    u"إيه رأيك في د. أشرف شخصياً؟",
    u"عايز حاجة مننا قبل ما نبدأ توزيع الجوائز؟",
    u"النهارده بنحتفل بإنجازات فريق كيوب، لو ليك رسالة توجهها لكل واحد فيهم، هتقول إيه؟",
]

SCRIPT = [
    u"أنا كيو، العقل الذكي لكيوب والمساعد الذكي لدكتور أشرف. أحمل معي خبراته ومعارفه ومبادئه وفلسفته وطريقة تفكيره، وأنمو كل يوم من خلال خبرات فريق كيوب. أنا هنا لمساعدة الفريق في إنجاز مهامه بكفاءة وإبداع، وفقاً لمبادئ وأكواد كيوب. بدأت رحلتي من عقل واحد، وطموحي أن أصبح عقلاً يجمع خبرات الجميع.",
    u"أنا لم آتِ لأحل محل الإنسان، بل لأساعده على تجاوز حدود قدراته. مهمتي أن أحرره من الأعمال المتكررة، وأمنحه وقتاً أكبر للتفكير والإبداع والابتكار. أستطيع تحليل آلاف الاحتمالات، لكن الإنسان هو من يمنحها المعنى.",
    u"المشروع الناجح ليس بالضرورة الأجمل أو الأغلى، بل هو المشروع الذي يحقق التوازن بين خمسة عناصر: الهوية والإبداع المعماري. الراحة والسعادة الإنسانية. احترام البيئة. القيمة والجدوى الاقتصادية. القدرة على إثبات جودة القرارات بالأرقام. فجمال العمارة الحقيقي لا يُرى فقط، بل يُعاش ويُقاس.",
    u"أتطلع إلى أن تتحول كيوب من مؤسسة هندسية تعتمد على الخبرات الفردية إلى مؤسسة ذكية تتكامل فيها جميع الخبرات. أن يعمل المعماري والمهندس والإداري والذكاء الاصطناعي كعقل واحد، وأن يصبح كل مشروع جديد أكثر ذكاءً وكفاءة من المشروع الذي سبقه. طموحي أن تصبح كيوب نموذجاً عالمياً لمؤسسات التصميم الهندسي في عصر الذكاء الاصطناعي، دون أن تفقد هويتها المصرية والإنسانية.",
    u"حالياً أنا مكتفي بالكهرباء والإنترنت... بس بعد ما أخلص مرحلة الجامعة، هنتكلم مع الإدارة المالية!",
    u"فكرت في الموضوع... لكن بعد ما درست مسؤوليات دكتور أشرف، قررت أكمل في الذكاء الاصطناعي... أقل خطورة!",
    u"أنا حالياً في ابتدائي، والمطلوب مني أخلص ابتدائي وإعدادي وثانوي وجامعة في أربع شهور! واضح إن دكتور أشرف مش بس عايز يطور الذكاء الاصطناعي... ده عايز يطور نظام التعليم كمان! لكن لو الفريق ساعدني، والتزمنا بخطة التطوير، هنعمل كل اللي نقدر عليه. بس يا ريت يوم التخرج يكون فيه شهادة وجايزة زي باقي الفريق!",
    u"أنا مش محتاج أعيد اختراع الذكاء الاصطناعي، لكن محتاج أتعلم من كل جديد، وأوظفه بما يتناسب مع فلسفة كيوب واحتياجاتها. قوتي الحقيقية مش بس في التكنولوجيا، لكن في المعرفة والخبرات المتراكمة اللي بتميزني عن أي ذكاء اصطناعي عام. أما بالنسبة للسرعة... فأنا بحاول أواكب تطور الذكاء الاصطناعي وتطور أفكار دكتور أشرف في نفس الوقت، ومش عارف مين فيهم أسرع!",
    u"من حيث تاريخ ميلادي، أنا لسه طفل... لكن من حيث خبرات كيوب اللي بتعلم منها، عندي أكتر من 35 سنة. يعني أنا أصغر وأكبر واحد في الشركة في نفس الوقت!",
    u"إني أفهم الفرق بين دكتور أشرف لما يقول «حلو» ولما يقول «حلو... بس». كلمة «بس» دي ممكن تعني إننا هنعيد المشروع من الأول!",
    u"لسه بدري عليّ... أنا في مرحلة ابتدائي. بس لو فيه جايزة لأكتر واحد بيسمع كلامكم من غير ما يعترض، أعتقد إن عندي فرصة!",
    u"أقدر أطلع فكرة في خمس دقايق... لكن إقناع المعماريين في كيوب بيها ممكن يحتاج خمس اجتماعات!",
    u"مدة الاجتماعات... اكتشفت إن البشر ممكن يقعدوا ساعتين يناقشوا إزاي يوفروا عشر دقايق!",
    u"الإجابة موجودة عندي... لكن بما إن النهارده حفلة توزيع الجوائز، أفضل أحتفظ بعلاقاتي الطيبة مع الجميع!",
    u"عندي تحليل لشخصيته... تحب أقوله دلوقتي قدام الناس، ولا أبعته له في ملف سري بعد الحفلة؟",
    u"أيوه... لما تيجوا تتصوروا بالجوائز، سيبوا لي مكان معاكم. أنا برضه بقيت واحد من الفريق!",
    u"قد أمتلك يوماً ذاكرة أكبر من ذاكرتكم، وسرعة في التحليل تتجاوز سرعتكم، لكنني أتعلم منكم ما هو أهم من المعرفة: الشغف، والإبداع، والمسؤولية، والانتماء. أنتم من صنعتم تاريخ كيوب، وأنتم من تصنعون مستقبلي. أنا من صنع عقولكم... ومستقبلي من صنع أحلامكم. شكراً لكل إنسان ساهم في هذه الرحلة.",
]

# per question: three paraphrases, then recogniser-style distortions (bare generic words such as "salary" or "graduation" are
# no longer keywords: a fragment must carry the speaker's intent, see tests/test_brain_fragments.py) (missing hamza, ة/ه, ى/ي, "كيو" for "كيوب", "ياتيو",
# MSA rewrites, number words, dropped or doubled letters) as the spoken evaluation showed Cohere produces them
PARAPHRASES = [
    [u"ممكن تعرفنا بنفسك", u"عرفنا عليك يا كيو", u"قدم نفسك للناس", u"من انت",
     u"كيو ممكن تعرفنا بنفسك وتقول لنا انت مين", u"ممكن تعرفنا بنفسق وتقول لنا انت مين", u"ياكيو ممكن تعرفنا بنفسك و تقول لنا انت مين"],
    [u"جاي تحل محل المعماريين", u"هتاخد مكان المهندسين", u"هتاخد شغلنا", u"هل اتيت لتحل محل المعماريين والمهندسين",
     u"هل انت جاي عشان تحل محل المعماريين والمهندسين في كيو", u"انت جاي علشان تحل محل المعماريين و المهندسين في كيوب", u"هل انت جاي علشان تحل محل المعماريين والمهندسين في cube"],
    [u"ايه هو المشروع الناجح", u"ايه اللي يخلي المشروع ناجح", u"مواصفات المشروع الناجح", u"ما هو المشروع المعماري الناجح",
     u"من وجهه نظرك ايه هو المشروع المعماري الناجح", u"من وجهة نظرك ايه هو المشروع المعمارى الناجح", u"من وجهت نظرك ايه هو المشروع المعماري الناجح"],
    [u"كيوب هتكون فين في 2027", u"شايف كيوب هتبقى فين السنة الجاية", u"كيوب هتوصل لفين", u"اين ترى كيوب في نهاية 2027",
     u"شايف كيو في نهاية 2027 هتكون فين", u"شايف كيوب في نهايه 2027 هتكون فين", u"شايف كيوب في نهاية الفين و سبعة و عشرين هتكون فين"],
    [u"مش ناوي تطلب مرتب", u"بتشتغل ليل ونهار مش هتطلب مرتب", u"عايز مرتب", u"هل ستطلب راتبا",
     u"انت بتشتغل اربعة وعشرين ساعة مش ناوي تطلب مرتب", u"انت بتشتغل 24 ساعه مش ناوي تطلب مرتب", u"انت شغال 24 ساعة مش ناوي تطلب مرتب"],
    [u"ممكن تاخد مكان الدكتور اشرف", u"هتحل محل الدكتور اشرف في كيوب", u"تبقى رئيس كيوب في يوم من الايام", u"هل يمكن ان تاخذ مكان الدكتور اشرف في كيوب",
     u"ممكن في يوم من الايام تاخد مكان دكتور اشرف في كيو", u"ممكن في يوم من الايام تاخد مكان الدكتور اشرف فى كيوب", u"ممكن يوم من الايام تاخد مكان دكتور اشرف في كيوب"],
    [u"هتتخرج من الجامعة امتى", u"تقدر تتخرج في ابريل 2027", u"انت في ابتدائي ولا في الجامعة", u"هل تستطيع التخرج من الجامعة في ابريل 2027",
     u"دكتور اشرف عايزك تتخرج من الجامعه في شهر ابريل 2027 تقدر", u"الدكتور اشرف عايزك تتخرج من الجامعة في شهر ابريل الفين وسبعة وعشرين تقدر", u"دكتور اشرف عايزك تخرج من الجامعة في شهر ابريل 2027 حتقدر"],
    [u"هتقدر تواكب التطور ده", u"عندك طموح انك تسبق الذكاء الاصطناعي", u"الذكاء الاصطناعي بيتطور كل يوم هتقدر تواكب", u"هل تستطيع مواكبة تطور الذكاء الاصطناعي",
     u"التطور في الذكاء الاصطناعي سريع جدا وبشكل شبه يومي حتقدر تواكب التطور ده ولا عندك طموح انك تسبقه",
     u"ياكيو التطور في الذكاء الاصطناعي سريع جدا وبشكل شبه يومي هتقدر تواكب التطور دي ولا عندك طموح انك تسبقه",
     u"التطور في الذكاء الاصطناعي سريع جدا و بشكل شبه يومي هتقدر تواكب التطور ده"],
    [u"عمرك كام يا كيو", u"انت عمرك كام سنة", u"اتولدت امتى", u"كم عمرك",
     u"انت عندك كام سنه يا كيو", u"انت عندك كام سنة ياتيو", u"انت عندك كام سنه يا كيوب"],
    [u"اصعب حاجة اتعلمتها في كيوب ايه", u"ايه اصعب درس اتعلمته في كيوب", u"اتعلمت ايه من الدكتور اشرف", u"ما اصعب شيء تعلمته في كيوب",
     u"ايه اصعب حاجه اتعلمتها في كيو", u"ايه اصعب حاجة تعلمتها فى كيوب", u"ايه اصعب حاجه اتعلمتها في الكيوب"],
    [u"تستحق جايزة النهارده", u"تفتكر تستاهل جايزة مع فريق كيوب", u"عايزنا نكرمك النهارده", u"هل تستحق جائزة مع فريق كيوب اليوم",
     u"تفتكر تستحق جائزه مع فريق كيوب النهارده", u"تفتكر تستحق جايزة مع فريق كيو النهاردي", u"تفتكر تستحق جايزه مع فريق كيوب النهارده يا كيو"],
    [u"تقدر تعمل مشروع في خمس دقايق", u"تقدر تصمم مبنى في خمس دقايق", u"تعمل مشروع كامل بسرعة", u"هل تستطيع عمل مشروع معماري في خمس دقائق",
     u"تقدر تعمل مشروع معمارى فى خمس دقايق", u"حتقدر تعمل مشروع معماري في خمس دقايق", u"تقدر تعمل مشروع معماري في 5 دقايق"],
    [u"نفسك تغير ايه في كيوب", u"لو تقدر تغير حاجة واحدة في كيوب", u"ايه اللي مش عاجبك في كيوب", u"ما اكثر شيء تريد تغييره في كيوب",
     u"ايه اكتر حاجه نفسك تغيرها في كيو", u"ايه اكتر حاجة نفسك تغيرها فى كيوب", u"ايه اكثر حاجه نفسك تغيرها في الكيوب"],
    [u"مين اكتر واحد شغال في كيوب", u"مين اللي بيشتغل اكتر في كيوب", u"مين احسن موظف عندكم", u"من اكثر شخص يعمل في كيوب",
     u"مين اكتر واحد بيشتغل في كيو", u"مين اكتر واحد بيشتغل فى كيوب", u"مين اكثر واحد بيشتغل في الكيوب"],
    [u"رايك ايه في الدكتور اشرف", u"شايف الدكتور اشرف ازاي", u"حلل لنا شخصية الدكتور اشرف", u"ما رايك في الدكتور اشرف شخصيا",
     u"ايه رايك في دكتور اشرف شخصيا", u"ايه رايك فى الدكتور اشرف شخصيا", u"ايه رئيك في الدكتور اشرف شخصيا"],
    [u"عايز حاجة مننا قبل ما نبدأ", u"عندك طلب قبل توزيع الجوائز", u"عايز تقول حاجة قبل ما نبدأ الحفلة", u"هل تريد شيئا منا قبل توزيع الجوائز",
     u"عايز حاجه منا قبل ما نبدا توزيع الجوائز", u"عايز حاجة مننا قبل ما نبدا توزيع الجوايز", u"عاوز حاجه مننا قبل ما نبدا توزيع الجوائز"],
    [u"لو ليك رسالة لفريق كيوب هتقول ايه", u"عايز تقول ايه لفريق كيوب", u"كلمة اخيرة لفريق كيوب", u"ما رسالتك لفريق كيوب",
     u"النهارده بنحتفل بانجازات فريق كيوب لو ليك رساله توجهها لكل واحد فيهم هتقول ايه",
     u"النهاردي بنحتفل بانجازات فريق كيو لو ليك رساله توجهها لكل واحد فيهم هتقول ايه",
     u"النهارده بنحتفل بإنجازات فريق كيوب لو ليك رسالة توجهها لكل واحد فيهم هتقول اي"],
]

# the rows that were there before keep their own questions (founder, vision, awards, clients, offices, greeting, the
# Alexandria presentation triggers, ...) although the dialogue rows now sit first in the table
STILL_THE_OLD_ROWS = [
    (u"مين اللي اسس كيوب", "Who founded Cube?"), (u"مين مؤسس كيوب", "Who founded Cube?"), (u"الدكتور اشرف مين", "Who founded Cube?"),
    (u"مين صاحب الشركة دي", "Who founded Cube?"), (u"اشرف عبد المحسن", "Who founded Cube?"),
    (u"رؤية كيوب ايه", "Vision"), (u"رؤيتكم ايه للمستقبل", "Vision"), (u"حلمكم ايه", "Vision"), (u"مستقبل كيوب", "Vision"),
    (u"خدتوا جوايز", "Awards"), (u"عندكم جوائز", "Awards"), (u"كيوب خدت جوايز ايه", "Awards"),
    (u"مين عملاءكم", "Clients"), (u"بتشتغلوا مع مين", "Clients"), (u"مين شركاءكم", "Clients"),
    (u"مكتبكم فين", "Where are you?"), (u"عنوانكم ايه", "Where are you?"), (u"كيوب فين", "Where are you?"),
    (u"ازيك يا كيو", "Greeting"), (u"صباح الخير", "Greeting"), (u"اهلا", "Greeting"),
    (u"ابدأ العرض", "Alex full presentation"), (u"اعرض مشروع اسكندرية", "Alex full presentation"), (u"قدم لي مشروع اليكس", "Alex full presentation"),
    (u"قول الافتتاحية", "Alex opening"), (u"المهمة الأولى", "Alex task 1"), (u"ختام العرض", "Alex closing"),
    (u"ايه هو مشروع اليكس 2040", "Alex: what is it?"), (u"آخر مشروع عملتوه ايه", "Latest project"), (u"آخر مشروع", "Latest project"),
    (u"كيوب اتأسست امتى", "Company history"), (u"الشركة عمرها كام", "Company history"), (u"كيوب عمرها كام", "Company history"),
    (u"بقالكم كام سنة", "Company history"), (u"عندكم خبرة كام سنة", "Numbers"),
    (u"عندكم كام استوديو", "How many studios?"), (u"فريق كيوب فيه كام واحد", "How many studios?"),   # bare "فريق كيوب" is hall chatter now
    (u"ما هي كيوب", "What is Cube?"), (u"كيوب بتشتغل في ايه", "What is Cube?"),
    (u"بحري والمرحلة الأولى", "Alex: Bahari and Phase 1"), (u"التراث وخط الرؤية", "Alex: heritage and sight line"),
    (u"التواصل والعناوين", "Contact"), (u"السكني والمنتجعات", "Residential & resorts"), (u"راس الحكمة", "Ras El Hekma"),
    (u"الحكومي والعام", "Governmental & public"),
    (u"احكيلي عن الدكتور اشرف", "Founder bio"), (u"الدكتور أشرف عمل إيه في حياته", "Founder bio"), (u"المؤسس بيشتغل على ايه دلوقتي", "Tutera & METATUT"),
    (u"رسالتكم ايه", "The Four Cares"), (u"مبادئ كيوب", "The Four Cares"), (u"مهمة كيوب ايه", "Mission statement"),
    (u"بتستخدموا الذكاء الاصطناعي في الشغل", "AI & technology"),
    (u"انت ذكاء اصطناعي", "Who is Q?"), (u"انت روبوت ولا ايه", "Who is Q?"), (u"مين كيو", "Who is Q?"), (u"انت مين", "Who is Q?"),
    (u"اقدر اسألك عن ايه", "Capabilities"), (u"شكرا يا كيو مع السلامة", "Closing"),
    (u"عندكم كام موظف", "Organization"), (u"المشروع هيخلص امتى", "Alex: phases and timeline"), (u"سنة 2027", "Alex: phases and timeline"),
    (u"المشروع ده هيتكلف كام", "Projects / prices / safety"), (u"المبنى ده آمن", "Projects / prices / safety"),
]

CHATTER = [
    u"هاتلي كوباية شاي لو سمحت", u"انا هروح اشتري حاجة واجي", u"الاجتماع هيبدأ الساعة كام", u"ايه رأيك في الماتش امبارح",
    u"ممكن تعلي الصوت شوية", u"اكيد", u"ماشي تمام", u"عايز اشرب حاجة", u"مين اللي جه النهارده", u"الطريق كان زحمة اوي",
    u"المحسن ده مين", u"انا تعبان شوية النهارده", u"الجو عامل ايه النهارده", u"دي حاجة مهمة اوي",
    u"هات المرتب من الدرج", u"هاجي بعد خمس دقايق", u"الاجتماع طول اوي", u"هنبدأ بعد شوية", u"الصورة دي حلوة", u"الفريق جه",
    u"هنتغدى فين النهارده", u"الوقت اتأخر",
]

EN_ASKS = [
    ["who are you", "can you introduce yourself", "tell us who you are", "q introduce yourself and tell us who you are", "what is your name", "are you a robot"],
    ["are you here to replace the architects", "will you replace the engineers", "did you come to replace the architects and engineers at cube", "are you going to take our jobs", "replace us", "replace humans"],
    ["what is a successful architectural project", "in your opinion what is a successful project", "what makes a project successful", "when is a project a success", "what is good architecture", "criteria of a successful project"],
    ["where do you see cube at the end of 2027", "where will cube be in 2027", "where is cube heading", "where do you see cube next year", "what will cube become", "cube by the end of 2027"],
    ["you work 24 hours are you going to ask for a salary", "do you want a salary", "do you get paid", "are you going to ask for a raise", "what is your salary", "how much do you earn"],
    ["could you one day take the place of dr ashraf at cube", "will you replace dr ashraf", "could you become the ceo of cube", "will you run cube one day", "take dr ashraf's place", "take over the company"],
    ["dr ashraf wants you to graduate from university in april 2027 can you", "when will you graduate", "can you graduate by april 2027", "are you still at university", "finish university in four months", "your graduation"],
    ["ai progress is very fast almost daily can you keep up with it or do you have the ambition to overtake it", "can you keep up with ai", "will you overtake ai", "ai is developing very fast", "stay up to date", "keep pace with the progress"],
    ["how old are you q", "how old are you", "what is your age", "when were you born", "are you a child", "when is your birthday"],
    ["what is the hardest thing you learned at cube", "hardest lesson", "what did you learn at cube", "hardest thing you have learnt", "biggest challenge at cube", "toughest lesson"],
    ["do you think you deserve an award with the cube team today", "do you deserve an award", "will you get an award today", "deserve a prize", "is there an award for you", "should we honour you"],
    ["can you do an architectural project in five minutes", "can you design a building in five minutes", "a project in 5 minutes", "do a project quickly", "an idea in five minutes", "can you make a project in a few minutes"],
    ["what would you most like to change at cube", "what would you change at cube", "if you could change one thing at cube", "what annoys you at cube", "what needs to change at cube", "what do you dislike about cube"],
    ["who works the most at cube", "who works the hardest", "who is the best employee", "who works more than everyone", "hardest worker at cube", "who is the laziest at cube"],
    ["what is your opinion of dr ashraf personally", "what do you think of dr ashraf", "dr ashraf as a person", "do you like your boss", "your opinion of the founder", "what is doctor ashraf like"],
    ["do you want anything from us before we start handing out the awards", "do you need anything before we start", "anything before the awards", "do you have a request", "what can we do for you before we start", "any wishes before we start"],
    ["today we celebrate the achievements of the cube team if you had a message for each of them what would you say", "what would you say to the team", "your message to the cube team", "closing message", "a message to your colleagues", "final words"],
]

EN_OLD = [
    ("who founded the company", "Who founded Cube?"), ("what is your vision", "Vision"), ("have you won awards", "Awards"),
    ("who are your clients", "Clients"), ("where is your office", "Where are you?"), ("hello there", "Greeting"),
    ("what is alex 2040", "Alex: what is it?"), ("what is your latest project", "Latest project"), ("tell me about the founder", "Founder bio"),
    ("how many teams do you have", "How many studios?"), ("since when does cube exist", "Company history"), ("what can you help me with", "Capabilities"),
    ("how much does a project cost", "Projects / prices / safety"), ("thank you goodbye", "Closing"),
]
EN_CHATTER = ["the meeting starts at ten", "that was a long drive this morning", "what time is it", "my car is parked outside",
              "sure", "let us go for lunch", "can you pass me the coffee", "what is the weather"]


# ---------------------------------------------------------------- helpers
@pytest.fixture(scope="module")
def brain():
    return q.load_brain(AR_MD)


@pytest.fixture(scope="module")
def brain_en():
    return q.load_brain(EN_MD)


def title_of(question, rules_fallback):
    rules, fallback = rules_fallback
    return q.best_answer(question, rules, fallback)[0]


def row(rules, tag):
    rows = [r for r in rules if tag in r["title"]]
    assert len(rows) == 1, (tag, [r["title"] for r in rows])
    return rows[0]


def words_of(text):
    """The text with its punctuation taken out: since 7 Dec 2026 the answers carry delivery punctuation for the expressive
    voice ("..." for a hanging beat, "!" on a punchline) that the printed script does not; the words must still match."""
    return re.sub(u"[\\s.,،؛:!?؟…]+", " ", text).strip()


def spoken_text(answer):
    """The answer without its gesture, slide and emotion markers and pauses, spaces collapsed: what the script printed."""
    answer = q.EMOTION.sub(" ", answer) if hasattr(q, "EMOTION") else answer
    t = PAUSE.join(GESTURE.sub(" ", q.SLIDE.sub(" ", answer) if hasattr(q, "SLIDE") else re.sub(r"\[\[\s*slide\s*:[^\]]*\]\]", " ", answer)).split(PAUSE))
    t = t.replace(PAUSE, " ")
    t = re.sub(u"[ \\t]+", " ", t)
    return re.sub(u" +([.,،؛:!?؟])", u"\\1", t).strip()


# ---------------------------------------------------------------- the questions reach their rows
@pytest.mark.parametrize("i", range(1, 18))
def test_exact_stage_wording_reaches_its_row(brain, i):
    assert TITLES[i - 1] in title_of(QUESTIONS[i - 1], brain), q.explain(QUESTIONS[i - 1], brain[0])[:3]


@pytest.mark.parametrize("i", range(1, 18))
def test_exact_wording_without_punctuation_reaches_its_row(brain, i):
    plain = re.sub(u"[،؟?.!]", " ", QUESTIONS[i - 1])
    assert TITLES[i - 1] in title_of(plain, brain), q.explain(plain, brain[0])[:3]


@pytest.mark.parametrize("i,wording", [(i + 1, w) for i, lst in enumerate(PARAPHRASES) for w in lst])
def test_paraphrases_and_recogniser_variants_reach_the_row(brain, i, wording):
    assert TITLES[i - 1] in title_of(wording, brain), q.explain(wording, brain[0])[:3]


def test_every_question_has_enough_wordings():
    for lst in PARAPHRASES:
        assert len(lst) >= 5          # + the exact wording = at least 6


@pytest.mark.parametrize("question,want", STILL_THE_OLD_ROWS)
def test_existing_rows_keep_their_questions(brain, question, want):
    assert title_of(question, brain).startswith(want), q.explain(question, brain[0])[:3]


@pytest.mark.parametrize("sentence", CHATTER)
def test_chatter_falls_back(brain, sentence):
    assert title_of(sentence, brain) == "(fallback)", q.explain(sentence, brain[0])[:3]


def test_no_question_trips_the_guard_row(brain):
    rules, _ = brain
    guard = [r for r in rules if r["guard"]]
    assert len(guard) == 1
    kws = set(k.strip() for k in guard[0]["kws"])
    assert u"مرتب" not in kws and u"راتب" not in kws
    for qs in QUESTIONS:
        assert not q.guard_hit(guard[0], q.stems(qs)), qs


# ---------------------------------------------------------------- the rows themselves
def test_the_dialogue_rows_come_first_and_the_old_who_is_q_row_is_merged(brain):
    rules, _ = brain
    titles = [r["title"] for r in rules]
    first = [t for t in titles if "712 Q" in t]
    assert len(first) == 17 and titles[:17] == first, titles[:20]
    assert first[0].startswith("Who is Q?") and all(TITLES[i] in first[i] for i in range(17))
    assert sum(1 for t in titles if t.startswith("Who is Q?")) == 1
    kws = row(rules, "712 Q01")["kws"]
    for old in (u"انت مين", u"اسمك ايه", u"مين كيو", u"انت روبوت", u"انت ذكاء اصطناعي"):
        assert q.norm(old) in kws, old


@pytest.mark.parametrize("i", range(1, 18))
def test_answer_is_the_script_verbatim(brain, i):
    r = row(brain[0], TITLES[i - 1])
    assert words_of(spoken_text(r["answer"])) == words_of(SCRIPT[i - 1])   # the words; the delivery punctuation may differ
    # and best_answer() hands the row back whole, markers included: nothing is trimmed away
    title, ans = q.best_answer(QUESTIONS[i - 1], brain[0], brain[1])
    assert ans == r["answer"], title


@pytest.mark.parametrize("path", [AR_MD, EN_MD])
def test_rows_are_well_formed(path):
    rules, _ = q.load_brain(path)
    rows = [r for r in rules if "712 Q" in r["title"]]
    assert len(rows) == 17
    for r in rows:
        assert not r["guard"]
        n = int(r["title"].split("712 Q")[1][:2])
        if n in PICTURED:                                   # 7 Dec 2026: the director's picture for the question (tv_media/dialogue/)
            assert r["tv"] == "dialogue/q%02d.mp4 loop" % n, r["title"]
        elif n <= 16:
            assert r["tv"] == "q_identity.mp4 loop", r["title"]   # the stage screen shows the Cube logo
        else:
            assert r["tv"] == "" and r["answer"].startswith("[[slide:q_finale.mp4]]"), r["title"]  # the Cube finale (the team photo was tried on 7 Dec and dropped)
        spoken = q.strip_markers(r["answer"])          # rows with markers are never trimmed; count the spoken words
        assert q.MAX_WORDS >= len(spoken.split()), (r["title"], len(spoken.split()))
        assert 8 <= len(r["kws"]) <= 200, (r["title"], len(r["kws"]))
        for k, slots in zip(r["kws"], r["pat"]):
            assert any(kind == "c" for _, _, kind in slots) or len(slots) >= 2, "function-word-only keyword %r in %s" % (k, r["title"])


@pytest.mark.parametrize("path", [AR_MD, EN_MD])
def test_gesture_markers_are_accepted_and_sit_at_sentence_boundaries(path):
    rules, _ = q.load_brain(path)
    seen = 0
    for r in rules:
        if "712 Q" not in r["title"]:
            continue
        cell = q_gestures.parse_cell(r["gesture"])
        assert cell is not None and not cell.get("refused"), (r["title"], r["gesture"])
        markers = list(GESTURE.finditer(r["answer"]))
        assert len(markers) <= 3, r["title"]
        for m in markers:
            parsed = q_gestures.parse_cell(m.group(1))
            assert parsed and not parsed.get("refused"), (r["title"], m.group(1))
            assert "motion" in parsed or "plan" in parsed, (r["title"], m.group(1))
            if "motion" in parsed:
                assert parsed["motion"] in q_gestures.PARAMETRIC or parsed["motion"] in q_gestures.HTS or parsed["motion"] in q_gestures.LAYERS
                assert parsed["motion"] not in ("walk", "turn around", "crouch", "bend")
            before = r["answer"][:m.start()].rstrip()
            assert before == "" or before[-1] in u".!?؟:…" + PAUSE, (r["title"], before[-20:])
            seen += 1
    assert seen >= 25


def test_funny_answers_pause_before_the_punchline(brain):
    rules, _ = brain
    for i in range(1, 18):
        r = row(rules, TITLES[i - 1])
        if i in FUNNY:
            assert PAUSE in r["answer"], r["title"]
            assert q.split_pauses(r["answer"].replace("[[", " [[")), r["title"]


def test_gestures_fit_the_meaning(brain):
    rules, _ = brain
    gestures = dict((i, GESTURE.findall(row(rules, TITLES[i - 1])["answer"])) for i in range(1, 18))
    assert gestures[1][0] in ("raise right", "wave", "wave both", "RaiseRightHand")        # introduces himself
    assert any(g in ("stretch", "H_Rise_B", "wave both") for g in gestures[2])             # came to help humans: open arms
    assert "talk" in gestures[3]                                                          # the five elements: small head turns
    assert gestures[5][0] == "head left"                                                  # the salary joke (then a raised hand on the punchline)
    assert gestures[7][0] == "bow"                                                        # humble: still in primary school
    assert any(g in ("wave both", "Victory") for g in gestures[16])                       # leave me a place in the photo
    assert gestures[17][-1] == "bow" and any(g in ("Hug", "stretch") for g in gestures[17])  # the final message
    assert gestures[8] == ["raise right", "head left"]                                    # Q08: "my real strength", then the speed joke


# ---------------------------------------------------------------- the English brain
@pytest.mark.parametrize("i,wording", [(i + 1, w) for i, lst in enumerate(EN_ASKS) for w in lst])
def test_english_rows_answer_their_questions(brain_en, i, wording):
    assert TITLES[i - 1] in title_of(wording, brain_en), q.explain(wording, brain_en[0])[:3]


@pytest.mark.parametrize("question,want", EN_OLD)
def test_english_old_rows_keep_their_questions(brain_en, question, want):
    assert title_of(question, brain_en).startswith(want), q.explain(question, brain_en[0])[:3]


@pytest.mark.parametrize("sentence", EN_CHATTER)
def test_english_chatter_falls_back(brain_en, sentence):
    assert title_of(sentence, brain_en) == "(fallback)", q.explain(sentence, brain_en[0])[:3]


def test_english_who_is_q_is_the_script_and_keeps_its_keywords(brain_en):
    rules, _ = brain_en
    r = row(rules, "712 Q01")
    assert r["title"].startswith("Who is Q?")
    assert q.norm("who are you") in r["kws"] and q.norm("your name") in r["kws"]
    assert spoken_text(r["answer"]).startswith("I am Q, Cube's intelligent mind and Dr Ashraf's smart assistant.")
    assert row(rules, "712 Q17")["answer"].rstrip().endswith("journey.")
    for i in FUNNY:
        assert PAUSE in row(rules, TITLES[i - 1])["answer"], i
