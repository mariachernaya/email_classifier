CONFIG = {
    'email': {
        'imap_server': 'imap.gmail.com',
        'smtp_server': 'smtp.gmail.com',
        'username': '5chernaya5.5@gmail.com',
        'password': 'etolvrvdprkzancv',
        'redirect_to': 'topnikm@gmail.com',
        'check_interval': 30  # секунд
    },
    'telegram': {
        'bot_token': '8532785569:AAG37pBI0ZjHKTpB_NjZ5g-u139s7X_XOKo',
        'chat_id': '1641942596',
        'parse_mode': 'HTML'  # или 'Markdown', или None
    },
    'classification': {
        'categories': [
            'Волонтёрская деятельность на спортивных мероприятиях',
            'Волонтёрская деятельность для съёмок и промо-акций',
            'Участие студентов в культурно-массовых мероприятиях (зрители)',
            'Запросы на привлечение волонтёров',
            'Мероприятия краевого уровня',
            'Организационные вопросы',
            'Другое'
        ],
        'model_path': 'email_classifier.pkl',
        'vectorizer_path': 'tfidf_vectorizer.pkl',
        'min_confidence': 0.25  # минимальная уверенность для классификации
    },
    'pdf': {
        'extract_text': True,
        'max_pdf_size_mb': 10,  # максимальный размер PDF файла
        'save_attachments': False  # сохранять ли PDF файлы локально
    },
    'processing': {
        'start_time': None,  # Будет установлено при запуске программы
        'process_only_new': False,  # Обрабатывать только новые письма после запуска
        'mark_as_seen': True  # Помечать обработанные письма как прочитанные
    }
}