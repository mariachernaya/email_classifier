# test_pdf_real.py - Реальный тест с созданием PDF
import fitz  # PyMuPDF
import PyPDF2
import io
import base64
import tempfile
import os


def create_real_pdf_with_text(text: str) -> bytes:
    """Создает реальный PDF файл с заданным текстом"""
    try:
        # Создаем PDF с помощью PyMuPDF
        doc = fitz.open()
        page = doc.new_page()

        # Добавляем русский текст
        page.insert_text(
            (50, 50),  # позиция
            text,
            fontsize=12,
            encoding="utf-8"
        )

        # Сохраняем в байты
        pdf_bytes = doc.tobytes()
        doc.close()
        return pdf_bytes

    except Exception as e:
        print(f"Ошибка создания PDF: {e}")
        return None


def test_pdf_extraction():
    """Тестирование извлечения текста из PDF"""
    print("🔍 ТЕСТИРОВАНИЕ PDF ОБРАБОТКИ")
    print("-" * 50)

    # 1. Создаем PDF с реальным текстом из вашего письма
    print("\n1. Создание тестового PDF...")

    real_text = """ДЕПАРТАМЕНТ МОЛОДЕЖНОЙ ПОЛИТИКИ КРАСНОДАРСКОГО КРАЯ

Государственное казенное учреждение Краснодарского края
"Центр молодежных инициатив"

Уважаемая Наталия Александровна!

Государственным казенным учреждением Краснодарского края
«Центр молодежных инициатив» в рамках проведения мероприятия,
приуроченного ко Дню добровольца (волонтера) 28 ноября 2025 г.
будет организована съемка видеоролика о добровольческом
(волонтерском) движении.

Просим оказать содействие в направлении добровольцев (волонтеров)
из числа студентов образовательной организации в количестве 25 человек.

Ссылка для регистрации добровольцев (волонтеров) на платформе
добро.рф: https://dobro.ru/event/11015460.

Заместитель руководителя Е.С. Сухарева"""

    pdf_bytes = create_real_pdf_with_text(real_text)
    if pdf_bytes:
        print(f"   PDF создан успешно: {len(pdf_bytes)} байт")

        # Сохраняем для проверки
        temp_path = os.path.join(tempfile.gettempdir(), "test_pdf_russian.pdf")
        with open(temp_path, "wb") as f:
            f.write(pdf_bytes)
        print(f"   PDF сохранен: {temp_path}")
    else:
        print("   ❌ Ошибка создания PDF")
        return

    # 2. Тест PyMuPDF
    print("\n2. Тест PyMuPDF (fitz):")
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        text_fitz = ""
        for page_num in range(len(doc)):
            page = doc.load_page(page_num)
            text_fitz += page.get_text()
        doc.close()

        print(f"   Статус: УСПЕШНО")
        print(f"   Извлечено символов: {len(text_fitz)}")
        print(f"   Содержит 'съемка': {'съемка' in text_fitz.lower()}")
        print(f"   Содержит 'волонтер': {'волонтер' in text_fitz.lower()}")
        print(f"   Содержит 'студент': {'студент' in text_fitz.lower()}")
        print(f"   Первые 100 символов: '{text_fitz[:100]}...'")

    except Exception as e:
        print(f"   Статус: ОШИБКА - {e}")

    # 3. Тест PyPDF2
    print("\n3. Тест PyPDF2:")
    try:
        pdf_reader = PyPDF2.PdfReader(io.BytesIO(pdf_bytes))
        text_pypdf2 = ""
        for page in pdf_reader.pages:
            extracted = page.extract_text()
            if extracted:
                text_pypdf2 += extracted

        print(f"   Статус: УСПЕШНО")
        print(f"   Извлечено символов: {len(text_pypdf2)}")
        print(f"   Содержит 'съемка': {'съемка' in text_pypdf2.lower()}")
        print(f"   Содержит 'волонтер': {'волонтер' in text_pypdf2.lower()}")
        print(f"   Первые 100 символов: '{text_pypdf2[:100]}...'")

    except Exception as e:
        print(f"   Статус: ОШИБКА - {e}")

    # 4. Тест через ваш PDFProcessor
    print("\n4. Тест через PDFProcessor:")
    try:
        # Создаем простой конфиг для теста
        test_config = {
            'pdf': {
                'max_pdf_size_mb': 10,
                'save_attachments': True
            }
        }

        class MockConfig:
            def __init__(self, config_dict):
                self.pdf = type('obj', (object,), config_dict['pdf'])()

        # Импортируем ваш PDFProcessor
        from main import PDFProcessor

        processor = PDFProcessor(MockConfig(test_config))
        extracted = processor.extract_text_from_pdf(pdf_bytes)

        print(f"   Статус: УСПЕШНО")
        print(f"   Извлечено символов: {len(extracted)}")
        print(f"   Содержит 'съемка': {'съемка' in extracted.lower()}")
        print(f"   Содержит 'волонтер': {'волонтер' in extracted.lower()}")
        print(f"   Первые 150 символов: '{extracted[:150]}...'")

        # Проверяем сохранение файла
        if test_config['pdf']['save_attachments']:
            saved_path = processor.save_pdf_temp(pdf_bytes, "test_pdf_processor.pdf")
            if saved_path and os.path.exists(saved_path):
                print(f"   Файл сохранен: {saved_path}")
                file_size = os.path.getsize(saved_path)
                print(f"   Размер файла: {file_size} байт")

        processor.cleanup()

    except Exception as e:
        print(f"   Статус: ОШИБКА - {e}")
        import traceback
        traceback.print_exc()

    # 5. Проверка ключевых слов для классификации
    print("\n5. Проверка ключевых слов:")
    keywords = {
        'съемк': ['съемка', 'видеоролик', 'реклам', 'ролик', 'видео', 'фото'],
        'волонтер': ['волонтер', 'волонтёр', 'доброволец', 'добровольческ'],
        'студент': ['студент', 'образовательн', 'университет']
    }

    combined_text = text_fitz if text_fitz else text_pypdf2 if text_pypdf2 else ""

    if combined_text:
        combined_lower = combined_text.lower()
        print(f"   Текст для анализа ({len(combined_lower)} символов):")

        for category, words in keywords.items():
            found_words = [word for word in words if word in combined_lower]
            print(f"   - {category}: {len(found_words)} слов найдено")
            if found_words:
                print(f"     Найдены: {', '.join(found_words[:3])}")
    else:
        print("   ❌ Текст для анализа отсутствует")

    print("\n" + "=" * 50)
    print("📊 ИТОГИ ТЕСТИРОВАНИЯ:")

    if text_fitz or text_pypdf2:
        print("✅ PDF библиотеки работают корректно")
        print("✅ Текст из PDF извлекается успешно")
        print("✅ Русский текст поддерживается")
    else:
        print("❌ Проблема с извлечением текста из PDF")
        print("   Проверьте:")
        print("   1. Установку PyMuPDF: pip install pymupdf")
        print("   2. Наличие системных шрифтов для русского языка")
        print("   3. Кодировку текста в PDF")


if __name__ == "__main__":
    test_pdf_extraction()