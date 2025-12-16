# debug_email.py
import imaplib
import email
from email.header import decode_header
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import CONFIG


def analyze_email_structure():
    """Анализ структуры входящих писем"""
    print("🔍 АНАЛИЗ СТРУКТУРЫ ПИСЕМ")
    print("=" * 60)

    try:
        # Подключение
        mail = imaplib.IMAP4_SSL(CONFIG['email']['imap_server'])
        mail.login(CONFIG['email']['username'], CONFIG['email']['password'])
        mail.select('inbox')

        # Ищем последние 5 писем
        status, messages = mail.search(None, 'ALL')
        email_ids = messages[0].split()[-5:]  # Последние 5

        print(f"Найдено писем: {len(email_ids)}")

        for i, email_id in enumerate(email_ids):
            print(f"\n{'=' * 60}")
            print(f"📧 ПИСЬМО #{i + 1} (ID: {email_id})")

            # Получаем заголовки
            status, msg_data = mail.fetch(email_id, '(RFC822)')
            if status != 'OK':
                continue

            email_body = msg_data[0][1]
            mail_message = email.message_from_bytes(email_body)

            # Базовая информация
            subject = decode_header(mail_message.get('Subject', ''))[0][0]
            if isinstance(subject, bytes):
                subject = subject.decode('utf-8', errors='ignore')

            print(f"Тема: {subject[:50]}...")
            print(f"От: {mail_message.get('From', '')}")
            print(f"Дата: {mail_message.get('Date', '')}")
            print(f"Multipart: {mail_message.is_multipart()}")
            print(f"Content-Type: {mail_message.get_content_type()}")

            # Анализ структуры
            if mail_message.is_multipart():
                print("\n📑 СТРУКТУРА ПИСЬМА:")
                parts = list(mail_message.walk())
                print(f"Всего частей: {len(parts)}")

                for j, part in enumerate(parts):
                    content_type = part.get_content_type()
                    filename = part.get_filename() or ""
                    content_disp = str(part.get("Content-Disposition", ""))

                    print(f"\n  Часть {j}:")
                    print(f"    Type: {content_type}")
                    print(f"    Filename: {filename[:30]}")
                    print(f"    Disposition: {content_disp[:50]}")
                    print(f"    Size: {len(part.get_payload() or b'')} байт")

                    # Проверяем PDF
                    if filename.lower().endswith('.pdf'):
                        print(f"    ⚠️  ОБНАРУЖЕН PDF!")
                        # Сохраняем для проверки
                        pdf_data = part.get_payload(decode=True)
                        if pdf_data:
                            temp_path = f"debug_pdf_{email_id}_{j}.pdf"
                            with open(temp_path, 'wb') as f:
                                f.write(pdf_data)
                            print(f"    💾 PDF сохранен: {temp_path}")

            else:
                # Простое письмо
                print("\n📝 СОДЕРЖИМОЕ:")
                payload = mail_message.get_payload()
                if isinstance(payload, list):
                    print(f"Payload list: {len(payload)} элементов")
                else:
                    print(f"Текст: {len(str(payload))} символов")

            print("-" * 60)

        mail.logout()
        print("\n✅ Анализ завершен")

    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    analyze_email_structure()