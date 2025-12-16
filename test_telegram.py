#!/usr/bin/env python3
import requests
import json

# Замените на ваши данные из config.py
BOT_TOKEN = '8532785569:AAG37pBI0ZjHKTpB_NjZ5g-u139s7X_XOKo'
CHAT_ID = '1641942596'


def test_telegram():
    print("🔍 Тестирование подключения к Telegram...")

    # 1. Проверка бота
    print("\n1. Проверка информации о боте:")
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getMe"
    try:
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            bot_info = response.json()
            if bot_info.get('ok'):
                print(f"✅ Бот найден: {bot_info['result']['first_name']} (@{bot_info['result']['username']})")
            else:
                print(f"❌ Ошибка: {bot_info.get('description', 'Неизвестная ошибка')}")
                return False
        else:
            print(f"❌ HTTP ошибка: {response.status_code}")
            return False
    except Exception as e:
        print(f"❌ Ошибка подключения: {e}")
        return False

    # 2. Проверка chat_id
    print(f"\n2. Проверка chat_id ({CHAT_ID}):")

    # 3. Отправка тестового сообщения
    print("\n3. Отправка тестового сообщения:")
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    # Пробуем разные варианты
    test_messages = [
        {"text": "📧 Тест системы классификации писем", "parse_mode": None},
        {"text": "<b>📧 Тест системы</b>\nПроверка форматирования", "parse_mode": "HTML"},
        {"text": "*📧 Тест системы*\nПроверка Markdown", "parse_mode": "Markdown"}
    ]

    for i, test_msg in enumerate(test_messages, 1):
        print(f"\n  Попытка {i}: {test_msg['parse_mode'] or 'без форматирования'}")

        payload = {
            'chat_id': CHAT_ID,
            'text': test_msg['text'],
            'disable_web_page_preview': True
        }

        if test_msg['parse_mode']:
            payload['parse_mode'] = test_msg['parse_mode']

        try:
            response = requests.post(url, json=payload, timeout=10)
            if response.status_code == 200:
                print(f"  ✅ Сообщение отправлено!")
                return True
            else:
                error_info = response.json() if response.content else {}
                print(f"  ❌ Ошибка {response.status_code}: {error_info}")

        except Exception as e:
            print(f"  ❌ Ошибка отправки: {e}")

    print(f"\n❌ Не удалось отправить сообщение")
    return False


def get_chat_id():
    """Получение chat_id через getUpdates"""
    print("\n📝 Получение chat_id через getUpdates:")
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getUpdates"

    try:
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if data.get('ok') and data.get('result'):
                updates = data['result']
                if updates:
                    print("📋 Найденные обновления:")
                    for update in updates:
                        if 'message' in update:
                            msg = update['message']
                            print(f"  👤 {msg['from'].get('first_name', '')} (@{msg['from'].get('username', '')})")
                            print(f"  💬 Chat ID: {msg['chat']['id']}")
                            print(f"  📝 Текст: {msg.get('text', '')[:50]}...")
                            print(f"  📅 Дата: {msg.get('date', '')}")
                            print("  " + "-" * 30)
                else:
                    print("ℹ️  Обновлений нет. Напишите боту /start и попробуйте снова.")
            else:
                print(f"❌ Ошибка API: {data.get('description', 'Неизвестная ошибка')}")
        else:
            print(f"❌ HTTP ошибка: {response.status_code}")
    except Exception as e:
        print(f"❌ Ошибка: {e}")


if __name__ == "__main__":
    print("=" * 50)
    print("🤖 ТЕСТИРОВАНИЕ TELEGRAM БОТА")
    print("=" * 50)

    # Сначала проверяем подключение
    if test_telegram():
        print("\n" + "=" * 50)
        print("🎉 ВСЕ ТЕСТЫ ПРОЙДЕНЫ УСПЕШНО!")
        print("=" * 50)
    else:
        print("\n" + "=" * 50)
        print("⚠️  ПРОБЛЕМЫ С TELEGRAM")
        print("=" * 50)

        # Предлагаем получить chat_id
        answer = input("\nХотите получить chat_id через getUpdates? (да/нет): ")
        if answer.lower() in ['да', 'д', 'yes', 'y']:
            get_chat_id()