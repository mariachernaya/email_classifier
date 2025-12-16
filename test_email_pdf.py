# test_email_pdf.py - Тест с реальным письмом
import sys
import os

# Добавляем путь к проекту
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from main import EmailProcessor, CONFIG


def test_email_with_pdf():
    """Тестирование обработки письма с PDF"""
    print("📧 ТЕСТИРОВАНИЕ ОБРАБОТКИ ПИСЬМА С PDF")
    print("-" * 50)

    try:
        # Создаем процессор
        processor = EmailProcessor(CONFIG)

        # Подключаемся к почте
        if not processor.connect_email():
            print("❌ Не удалось подключиться к почте")
            return

        print("✅ Подключение к почте успешно")

        # Получаем новые письма
        new_emails = processor.get_new_emails()
        print(f"📬 Найдено писем: {len(new_emails)}")

        # Проверяем каждое письмо на наличие PDF
        for i, email_info in enumerate(new_emails):
            print(f"\n📧 Письмо #{i + 1}:")
            print(f"   ID: {email_info['id']}")
            print(f"   Дата: {email_info['date_str'][:30]}")

            # Получаем полное письмо
            mail_message = processor.fetch_full_email(email_info['id'])
            if mail_message:
                # Извлекаем содержимое
                content = processor.extract_email_content(mail_message)

                print(f"   Текст: {len(content['text'])} символов")
                print(f"   HTML: {len(content['html'])} символов")
                print(f"   PDF вложений: {len(content['pdf_contents'])}")
                print(f"   Всего вложений: {len(content['attachments'])}")

                # Проверяем PDF
                if content['pdf_contents']:
                    print("\n   📎 PDF ВЛОЖЕНИЯ:")
                    for j, pdf_data in enumerate(content['pdf_contents']):
                        print(f"   PDF #{j + 1}:")
                        print(f"     Имя файла: {pdf_data.get('filename', 'N/A')}")
                        print(f"     Размер: {pdf_data.get('size', 0)} байт")
                        print(f"     Текст: {len(pdf_data.get('text', ''))} символов")
                        print(f"     Путь сохранения: {pdf_data.get('saved_path', 'Не сохранен')}")

                        # Проверяем ключевые слова в тексте PDF
                        pdf_text = pdf_data.get('text', '').lower()
                        if pdf_text:
                            keywords = ['съемка', 'волонтер', 'доброволец', 'студент', 'видеоролик']
                            found = [kw for kw in keywords if kw in pdf_text]
                            print(f"     Ключевые слова найдены: {len(found)}")
                            if found:
                                print(f"     Найдены: {', '.join(found[:5])}")
                else:
                    print("   ❌ PDF вложений не найдено")
                    print("   Проверьте:")
                    print("   1. Пришло ли письмо с PDF вложением")
                    print("   2. Не блокируется ли PDF Gmail")
                    print("   3. Правильно ли определяется Content-Type")

        processor.cleanup()

    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    test_email_with_pdf()