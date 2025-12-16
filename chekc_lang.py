# check_tesseract_langs.py
import subprocess
import sys


def check_tesseract_languages():
    """Проверка установленных языков Tesseract"""
    print("🔍 Проверка языков Tesseract OCR")

    try:
        # Запускаем tesseract --list-langs
        result = subprocess.run(
            ['tesseract', '--list-langs'],
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='ignore'
        )

        if result.returncode == 0:
            print("✅ Tesseract доступен")
            print("📋 Установленные языки:")
            lines = result.stdout.strip().split('\n')
            for line in lines[1:]:  # Пропускаем первую строку
                print(f"   - {line}")

            # Проверяем русский
            if 'rus' in result.stdout.lower():
                print("✅ Русский язык установлен")
            else:
                print("❌ Русский язык НЕ установлен!")
                print("   Скачайте rus.traineddata с:")
                print("   https://github.com/tesseract-ocr/tessdata/blob/main/rus.traineddata")
                print("   Поместите в C:\\Program Files\\Tesseract-OCR\\tessdata\\")
        else:
            print(f"❌ Ошибка: {result.stderr}")

    except FileNotFoundError:
        print("❌ Tesseract не найден в PATH")
    except Exception as e:
        print(f"❌ Ошибка: {e}")


if __name__ == "__main__":
    check_tesseract_languages()