# check_pdf_type.py
import fitz  # PyMuPDF
import os


def check_pdf_type(pdf_path):
    """Проверка типа PDF файла"""
    print(f"🔍 АНАЛИЗ PDF: {pdf_path}")
    print(f"📏 Размер: {os.path.getsize(pdf_path) / 1024:.1f} KB")

    try:
        doc = fitz.open(pdf_path)
        print(f"📄 Страниц: {len(doc)}")

        # Проверяем каждую страницу
        for page_num in range(len(doc)):
            page = doc.load_page(page_num)

            # 1. Получаем текст (если есть)
            text = page.get_text()
            print(f"\n📝 Страница {page_num + 1}:")
            print(f"   Текст: {len(text)} символов")

            # 2. Получаем изображения
            images = page.get_images()
            print(f"   Изображений: {len(images)}")

            # 3. Получаем векторы/рисунки
            drawings = page.get_drawings()
            print(f"   Рисунков/векторов: {len(drawings)}")

            # 4. Проверяем метаданные
            if page_num == 0:
                print(f"   Размер страницы: {page.rect}")

            # Если есть хоть немного текста - выводим его
            if text and len(text) > 0:
                print(f"   Первые 200 символов: '{text[:200]}...'")
                break  # Достаточно одной страницы

        # Проверяем метаданные документа
        print("\n📋 МЕТАДАННЫЕ PDF:")
        metadata = doc.metadata
        for key, value in metadata.items():
            if value:
                print(f"   {key}: {value}")

        # Проверяем, защищен ли PDF
        print(f"\n🔒 Защищен: {doc.is_encrypted}")
        if doc.is_encrypted:
            print("   ⚠️ PDF защищен паролем!")
            # Пробуем стандартный пароль (часто пустой)
            if doc.authenticate(""):
                print("   ✅ Открывается с пустым паролем")
            else:
                print("   ❌ Требуется пароль")

        doc.close()

    except Exception as e:
        print(f"❌ Ошибка: {e}")


if __name__ == "__main__":
    # Проверяем все PDF, сохраненные debug_email.py
    import glob

    pdf_files = glob.glob("debug_pdf_*.pdf")

    if pdf_files:
        for pdf_file in pdf_files:
            check_pdf_type(pdf_file)
            print("\n" + "=" * 60 + "\n")
    else:
        print("❌ PDF файлы не найдены")
        print("Сначала запустите debug_email.py")