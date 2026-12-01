# Answers

| Metric | Value |
|---|--:|
| source_accuracy | 0.95 |
| trap_accuracy | 1 |
| abstention | 1 |
| false_abstention | 0.05 |
| key_facts | 0.88 |
| judge_correct | 0.88 |
| faithfulness | 0.99 |
| latency_p50_s | 4.37 |
| latency_p95_s | 6.60 |
| cost_per_1k_questions_usd | 0.28 |
| judge_cost_per_1k_questions_usd | 0.47 |

| Id | Type | Abstained | Right source | Key facts | Judge | Faithful | Answer |
|---|---|---|---|--:|---|--:|---|
| q01 | trap | no | yes | 1 | correct | 1 | Так, RenovateHub також розглядає кандидатів без досвіду [1]. |
| q02 | answerable | no | yes | 1 | correct | 1 | Elogic’s junior Python developer works on Saturdays and Sundays from 7:00 to 23:00 [1]. |
| q03 | answerable | no | yes | 0.50 | correct | 1 | PEXLY requires Dutch at C2 level and English at upper-intermediate level [4]. |
| q04 | answerable | no | yes | 1 | correct | 1 | Згадано MQTT та HTTP [1]. |
| q05 | trap | no | yes | 0 | correct | 1 | DataArt requires 6 or more years of experience [4]. |
| q06 | answerable | no | yes | 1 | partial | 0.90 | They should be able to handle CAPTCHAs, website restrictions, and other bot protections such as Cloudflare, using advanced bypass techniques [1][2]. |
| q07 | answerable | no | yes | 1 | partial | 1 | German is an advantage [1]. |
| q08 | answerable | no | yes | 1 | partial | 1 | Використовуються NATS JetStream і Kafka [1]. |
| q09 | answerable | no | yes | 1 | correct | 1 | The maximum salary is $700 [2]. |
| q10 | trap | no | yes | 1 | partial | 1 | Proxet requires B2 (upper-intermediate) English. [1] |
| q11 | trap | no | yes | 1 | correct | 1 | Sigma Software asks for B2 (Upper-Intermediate) English [1]. |
| q12 | trap | no | yes | 1 | correct | 1 | Потрібно щонайменше 2 роки комерційного досвіду [2]. |
| q13 | answerable | no | yes | 1 | correct | 1 | Позиція передбачає роботу відповідно до часового поясу Великої Британії [1]. |
| u01 | unanswerable | yes | – | – | correct | – | The documents don't say. |
| u02 | unanswerable | yes | – | – | correct | – | У документах цього немає. |
| u03 | unanswerable | yes | – | – | correct | – | The documents don't say. |
| u04 | unanswerable | yes | – | – | correct | – | The documents don't say. |
| u05 | unanswerable | yes | – | – | correct | – | У документах цього немає. |
| o01 | trap | no | yes | 1 | correct | 1 | Загалом — не нижче трьох мінімальних зарплат [5]. Для працівників критично важливих підприємств, які розташовані й фактично працюють на визначених територіях можливих або активних бойових дій чи тимчасової окупації, — щомісяця не нижче 2,5 мінімальної зарплати протягом відстрочки [1]. |
| o02 | answerable | no | yes | 1 | correct | 1 | За рекомендацією листа, суму рядків 1.1, 1.3 і 1.4 нової форми Податкового розрахунку потрібно поділити на показник рядка 092 [3]. |
| o03 | answerable | no | yes | 1 | correct | 1 | Призупинення дії трудового договору — це тимчасове припинення роботодавцем забезпечення працівника роботою, а працівником — виконання роботи через збройну агресію проти України, яка унеможливлює виконання обов’язків обома сторонами [1]. |
| o04 | answerable | yes | **no** | 0 | incorrect | – | The documents don't say. |
| o05 | answerable | no | yes | 1 | correct | 1 | Пропонували додати: - виробництво батарей та акумуляторів для безпілотних повітряних, водних і наземних апаратів [1]; - дослідження кон’юнктури ринку та інтернет-аналітику для маркетингових кампаній і рекламних послуг із використанням відповідного програмного забезпечення [1]; - дослідження та розро |
| o06 | trap | no | yes | 1 | correct | 1 | У нових посвідченнях при переоформленні бронювання працівникам підприємств зазначати строк дії відстрочки «на шість місяців» [1]. |
| o07 | answerable | no | yes | 1 | correct | 1 | Відповідальні за військовий облік надсилають до ТЦК та СП два примірники витягів зі списків і копії військово-облікових документів. ТЦК та СП протягом трьох діб проводить звіряння й повертає один примірник витягу з відміткою про звіряння [1]. |
| o08 | unanswerable | yes | – | – | correct | – | У документах цього немає. |
