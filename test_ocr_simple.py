# test_ocr_simple.py
import os
import sys


def check_ocr_dependencies():
    """Проверка зависимостей OCR"""
    print("🔍 ПРОВЕРКА ЗАВИСИМОСТЕЙ OCR")
    print("=" * 50)

    # 1. Проверка Python библиотек
    libs = ['pytesseract', 'PIL', 'pdf2image']
    for lib in libs:
        try:
            if lib == 'PIL':
                import PIL
            elif lib == 'pdf2image':
                import pdf2image
            else:
                __import__(lib)
            print(f"✅ {lib}: Установлен")
        except ImportError:
            print(f"❌ {lib}: НЕ установлен")

    # 2. Проверка Tesseract (Windows)
    if os.name == 'nt':
        print("\n🔍 ПРОВЕРКА TESSERACT (Windows):")
        tesseract_paths = [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        ]
        found = False
        for path in tesseract_paths:
            if os.path.exists(path):
                print(f"✅ Tesseract найден: {path}")
                found = True
                break
        if not found:
            print("❌ Tesseract не найден!")
            print("   Скачайте: https://github.com/UB-Mannheim/tesseract/wiki")
            print("   При установке выберите русский язык")

    # 3. Проверка Poppler (для pdf2image)
    print("\n🔍 ПРОВЕРКА POPPLER (для pdf2image):")
    try:
        import pdf2image
        # Проверяем, есть ли poppler в PATH
        import subprocess
        try:
            result = subprocess.run(['pdftoppm', '-v'], capture_output=True, text=True)
            if 'pdftoppm' in result.stdout or 'pdftoppm' in result.stderr:
                print("✅ Poppler найден в PATH")
            else:
                print("⚠️  Poppler не найден в PATH")
                print("   Скачайте: https://github.com/oschwartz10612/poppler-windows/releases")
                print("   Распакуйте и добавьте bin/ в PATH")
        except:
            print("⚠️  Poppler не найден в PATH")
    except:
        pass

    print("\n" + "=" * 50)
    print("📋 РЕКОМЕНДАЦИИ:")
    print("1. Установите Tesseract OCR с русским языком")
    print("2. Установите Poppler и добавьте в PATH")
    print("3. Перезапустите терминал/IDE после установки")
    print("4. Запустите: pip install pytesseract pillow pdf2image")


if __name__ == "__main__":
    check_ocr_dependencies()