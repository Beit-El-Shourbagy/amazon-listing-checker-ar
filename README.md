# فاحص ملفات منتجات أمازون بالعربية

أداة مفتوحة المصدر تساعد البائعين الناطقين بالعربية على فحص ملفات منتجات أمازون قبل رفعها، واكتشاف المشاكل الشائعة مبكرًا بدل انتظار تقرير المعالجة.

## ما الذي تفحصه الأداة؟

- غياب أعمدة SKU أو العنوان أو السعر أو الكمية أو الصورة الرئيسية
- القيم المطلوبة الناقصة
- تكرار SKU أو عنوان المنتج
- تكرار الكلمات داخل العنوان والعناوين الطويلة
- السعر أو الكمية أو الوزن أو المقاسات غير الصالحة
- المقاسات غير المكتملة
- روابط الصور غير الصالحة أو الصورة الرئيسية بصيغة WebP
- روابط الصور الإضافية غير الصالحة أو بصيغة WebP، في أعمدة `other_image_url1` إلى `other_image_url8` أو «رابط الصورة الإضافية» وأسمائها الشائعة في قوالب أمازون (الخلايا الفارغة مقبولة لأن الصور الإضافية اختيارية)

تدعم الأداة ملفات CSV وXLSX وXLSM، وتحاول العثور على صف العناوين حتى لو سبقته صفوف تعريفية في قالب أمازون.

## التشغيل

```bash
pip install amazon-listing-checker-ar
amazon-listing-check listings.xlsx
amazon-listing-check listings.xlsx --format json --output report.json
amazon-listing-check listings.xlsx --format csv --output report.csv
```

رمز الخروج `0` يعني عدم وجود ملاحظات، و`1` يعني وجود ملاحظات، و`2` يعني تعذر قراءة الملف.

## English

An open-source, Arabic-friendly command-line tool that checks Amazon listing spreadsheets before upload. It detects missing required fields, duplicate SKUs and titles, repeated title words, invalid prices or quantities, incomplete dimensions, and invalid or WebP main and additional image URLs.

## المساهمة

راجع [CONTRIBUTING.md](CONTRIBUTING.md). نرحب بقواعد فحص جديدة، وترجمات، وأمثلة من قوالب أمازون في الدول العربية بعد حذف أي بيانات خاصة.

## الترخيص

MIT — راجع [LICENSE](LICENSE).
