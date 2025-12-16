# fix_tesseract.py
import subprocess
import os
import urllib.request
import shutil


def fix_tesseract_russian():
    print("🔧 ИСПРАВЛЕНИЕ TESSERACT OCR")
    print("=" * 60)

    # 1. Проверяем Tesseract
    print("\n1. Проверка Tesseract...")
    try:
        result = subprocess.run(['tesseract', '--version'],
                                capture_output=True, text=True)
        print(f"✅ Tesseract найден: {result.stdout.split()[1]}")
    except FileNotFoundError:
        print("❌ Tesseract не найден в PATH!")
        print("   Установите: https://github.com/UB-Mannheim/tesseract/wiki")
        return False

    # 2. Проверяем языки
    print("\n2. Проверка языков...")
    try:
        result = subprocess.run(['tesseract', '--list-langs'],
                                capture_output=True, text=True, encoding='utf-8')
        langs = result.stdout.strip().split('\n')[1:]  # Пропускаем первую строку

        print(f"📋 Найдено языков: {len(langs)}")
        print(f"   Языки: {', '.join(langs[:10])}")

        has_russian = any('rus' in lang.lower() for lang in langs)
        if has_russian:
            print("✅ Русский язык установлен")
        else:
            print("❌ Русский язык НЕ установлен!")
            print("   Скачиваем rus.traineddata...")

            # Скачиваем русский языковой пакет
            url = "https://github.com/tesseract-ocr/tessdata/raw/main/rus.traineddata"
            tessdata_dir = r"C:\Program Files\Tesseract-OCR\tessdata"

            if not os.path.exists(tessdata_dir):
                tessdata_dir = r"C:\Program Files (x86)\Tesseract-OCR\tessdata"

            if os.path.exists(tessdata_dir):
                dest_path = os.path.join(tessdata_dir, "rus.traineddata")
                try:
                    urllib.request.urlretrieve(url, dest_path)
                    print(f"✅ Русский язык скачан: {dest_path}")
                except Exception as e:
                    print(f"❌ Ошибка скачивания: {e}")
            else:
                print(f"❌ Папка tessdata не найдена: {tessdata_dir}")

    except Exception as e:
        print(f"❌ Ошибка проверки языков: {e}")

    # 3. Тест с простым изображением
    print("\n3. Создаем тестовое изображение...")
    from PIL import Image, ImageDraw, ImageFont

    # Создаем изображение с русским текстом
    img = Image.new('RGB', (800, 200), color='white')
    d = ImageDraw.Draw(img)

    # Пробуем шрифт
    try:
        font = ImageFont.truetype("arial.ttf", 32)
    except:
        try:
            font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 32)
        except:
            font = ImageFont.load_default()

    # Рисуем текст
    text = "Краснодарский край Волонтеры Съемка 2025"
    d.text((50, 50), text, fill='black', font=font)

    # Сохраняем
    img.save("test_ocr_russian.png")
    print(f"✅ Тестовое изображение создано: test_ocr_russian.png")

    # 4. Тестируем OCR с разными настройками
    print("\n4. Тест OCR с разными настройками...")
    import pytesseract

    configs = [
        ('Просто', ''),
        ('Русский', '-l rus'),
        ('Русский+английский', '-l rus+eng'),
        ('PSM 3', '--psm 3 -l rus'),
        ('PSM 6', '--psm 6 -l rus'),
        ('PSM 6 OEM 3', '--psm 6 --oem 3 -l rus'),
        ('Только цифры', '-c tessedit_char_whitelist=0123456789'),
        ('Без цифр', '-c tessedit_char_blacklist=0123456789'),
    ]

    for name, config in configs:
        try:
            ocr_text = pytesseract.image_to_string(img, config=config)
            print(f"\n🔹 {name} ({config}):")
            print(f"   Результат: {ocr_text.strip()}")
        except Exception as e:
            print(f"\n🔹 {name}: Ошибка - {e}")

    print("\n" + "=" * 60)
    print("✅ Проверка завершена")
    return True


if __name__ == "__main__":
    fix_tesseract_russian()