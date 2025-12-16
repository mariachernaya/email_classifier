# test_real_pdf.py
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Откройте PDF, сохраненный debug_email.py
pdf_path = "debug_pdf_b'1271'_1.pdf"  # или другой файл

if os.path.exists(pdf_path):
    print(f"📄 Открываю PDF: {pdf_path}")

    # Используем ваш PDFProcessor
    from main import PDFProcessor, CONFIG

    processor = PDFProcessor(CONFIG)

    with open(pdf_path, 'rb') as f:
        pdf_content = f.read()

    text = processor.extract_text_from_pdf(pdf_content)

    print(f"📏 Размер файла: {len(pdf_content)} байт")
    print(f"📝 Извлечено символов: {len(text)}")
    print(f"\n📄 ПЕРВЫЕ 500 СИМВОЛОВ:")
    print("-" * 60)
    print(text[:500])
    print("-" * 60)

    # Проверяем ключевые слова
    keywords = ['съемка', 'волонтер', 'доброволец', 'студент', 'видеоролик', 'краснодар']
    found = []
    for kw in keywords:
        if kw in text.lower():
            found.append(kw)

    print(f"\n🔍 НАЙДЕННЫЕ КЛЮЧЕВЫЕ СЛОВА ({len(found)}):")
    print(", ".join(found) if found else "Не найдено")

    processor.cleanup()
else:
    print(f"❌ Файл {pdf_path} не найден")
    print("Сначала запустите debug_email.py")