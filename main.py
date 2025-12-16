#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Система автоматической классификации электронных писем
Обрабатывает только письма, пришедшие ПОСЛЕ запуска программы
"""

import imaplib
import email
from email.header import decode_header
import smtplib
import re
import os
import io
import tempfile
import pandas as pd
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.ensemble import RandomForestClassifier
import joblib
import logging
from datetime import datetime, timezone, timedelta
import sqlite3
import time
import requests
import ssl
import chardet
import warnings
import pytz
from typing import Optional, Dict, List, Tuple, Any
import mimetypes


try:
    import pytesseract
    from PIL import Image
    from pdf2image import convert_from_bytes
    OCR_SUPPORT = True
    print("✅ OCR библиотеки доступны")
except ImportError:
    OCR_SUPPORT = False
    print("⚠️  Библиотеки для OCR не установлены. Установите:")
    print("   pip install pytesseract pillow pdf2image")
    print("   Также установите Tesseract OCR и Poppler")

# Библиотеки для работы с PDF
try:
    import fitz  # PyMuPDF

    PDF_SUPPORT = True
except ImportError:
    try:
        import PyPDF2

        PDF_SUPPORT = True
    except ImportError:
        PDF_SUPPORT = False
        print("⚠️  Библиотеки для работы с PDF не установлены. Установите: pip install pymupdf PyPDF2")

# Отключаем предупреждения
warnings.filterwarnings('ignore')
ssl._create_default_https_context = ssl._create_unverified_context

# Импорт конфигурации
from config import CONFIG

# Устанавливаем время запуска программы
CONFIG['processing']['start_time'] = datetime.now(timezone.utc)
print(f"⏰ Время запуска программы: {CONFIG['processing']['start_time'].strftime('%Y-%m-%d %H:%M:%S %Z')}")

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    handlers=[
        logging.FileHandler('email_classifier.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


class TimeManager:
    """Менеджер времени для обработки только новых писем"""

    @staticmethod
    def parse_email_date(date_str: str) -> Optional[datetime]:
        """
        Парсинг даты из заголовка письма

        Args:
            date_str: Строка с датой из заголовка

        Returns:
            datetime в UTC или None при ошибке
        """
        if not date_str:
            return None

        try:
            # Парсим дату из заголовка
            date_tuple = email.utils.parsedate_tz(date_str)
            if date_tuple:
                timestamp = email.utils.mktime_tz(date_tuple)
                return datetime.fromtimestamp(timestamp, timezone.utc)
        except Exception as e:
            logger.warning(f"Ошибка парсинга даты '{date_str}': {e}")

        return None

    @staticmethod
    def is_email_after_start(email_date: Optional[datetime], start_time: datetime) -> bool:
        """
        Проверяет, пришло ли письмо после запуска программы

        Args:
            email_date: Дата письма (в UTC)
            start_time: Время запуска программы (в UTC)

        Returns:
            True если письмо пришло после запуска
        """
        if email_date is None:
            # Если дату не удалось распарсить, обрабатываем письмо
            return True

        return email_date >= start_time

    @staticmethod
    def format_datetime(dt: datetime) -> str:
        """Форматирование даты для отображения"""
        return dt.strftime('%Y-%m-%d %H:%M:%S %Z')


class PDFProcessor:
    """Класс для обработки PDF вложений"""

    def __init__(self, config):
        self.config = config['pdf']
        self.temp_dir = tempfile.mkdtemp(prefix='pdf_extract_')
        logger.info(f"📁 Временная директория для PDF: {self.temp_dir}")

    if OCR_SUPPORT and os.name == 'nt':
        try:
            # Автоматический поиск Tesseract
            tesseract_paths = [
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            ]
            for path in tesseract_paths:
                if os.path.exists(path):
                    pytesseract.pytesseract.tesseract_cmd = path
                    print(f"✅ Tesseract найден: {path}")
                    break
        except:
            pass

    def extract_text_with_ocr(self, pdf_content: bytes) -> str:
        """Извлечение текста из сканированного PDF с улучшенными настройками"""
        if not OCR_SUPPORT:
            return ""

        text = ""

        try:
            import fitz
            import io
            from PIL import Image, ImageEnhance, ImageFilter

            doc = fitz.open(stream=pdf_content, filetype="pdf")

            for page_num in range(len(doc)):
                page = doc.load_page(page_num)

                # Увеличиваем DPI для лучшего качества
                zoom = 300 / 72  # 300 DPI обычно достаточно
                mat = fitz.Matrix(zoom, zoom)
                pix = page.get_pixmap(matrix=mat, alpha=False, dpi=300)

                # Конвертируем в PIL Image
                img_data = pix.tobytes("png")  # Используем PNG вместо PPM
                img = Image.open(io.BytesIO(img_data))

                # Преобразуем в grayscale
                img = img.convert('L')

                # Пробуем разные методы предобработки
                # Метод 1: Автоконтраст
                from PIL import ImageOps
                img = ImageOps.autocontrast(img, cutoff=5)

                # Метод 2: Повышение резкости
                img = img.filter(ImageFilter.SHARPEN)

                # Метод 3: Увеличение контраста
                enhancer = ImageEnhance.Contrast(img)
                img = enhancer.enhance(1.5)

                # Сохраняем для отладки
                debug_path = os.path.join(self.temp_dir, f"page_{page_num + 1}_debug.png")
                img.save(debug_path, 'PNG')
                logger.info(f"💾 Отладочное изображение: {debug_path}")

                # Базовые настройки Tesseract для русского
                config_base = '--psm 6 --oem 3 -l rus'

                # Пробуем разные настройки
                configs_to_try = [
                    '--psm 1 --oem 3 -l rus',  # Автоматическая сегментация страницы с OSD
                    '--psm 3 --oem 3 -l rus',  # Полностью автоматическая сегментация без OSD
                    '--psm 6 --oem 3 -l rus',  # Единый блок текста
                    '--psm 11 --oem 3 -l rus',  # Разреженный текст
                    '--psm 12 --oem 3 -l rus',  # Разреженный текст с OSD
                ]

                best_text = ""
                best_score = 0

                for i, config in enumerate(configs_to_try):
                    try:
                        page_text = pytesseract.image_to_string(img, config=config)

                        # Оцениваем качество текста по количеству русских букв
                        russian_letters = sum(1 for c in page_text if 'а' <= c <= 'я' or 'А' <= c <= 'Я')
                        total_chars = len(page_text.replace(' ', '').replace('\n', ''))

                        if total_chars > 0:
                            score = russian_letters / total_chars
                            logger.debug(
                                f"📊 Настройка {i + 1}: {russian_letters} русских букв из {total_chars} (качество: {score:.1%})")

                            if score > best_score:
                                best_score = score
                                best_text = page_text
                    except Exception as e:
                        logger.warning(f"⚠️ Ошибка OCR с настройкой {i + 1}: {e}")

                # Если ни одна настройка не дала хорошего результата
                if best_score < 0.3:  # Меньше 30% русских букв
                    logger.warning("⚠️  OCR дал плохой результат, пробуем предобработку")

                    # Дополнительная обработка: бинаризация
                    import numpy as np
                    img_array = np.array(img)

                    # Автоматическое определение порога
                    from scipy import ndimage
                    try:
                        threshold = np.percentile(img_array, 30)
                        img_array = np.where(img_array < threshold, 0, 255)
                        img_processed = Image.fromarray(img_array.astype(np.uint8))

                        # Пробуем снова с базовыми настройками
                        best_text = pytesseract.image_to_string(img_processed, config='--psm 6 --oem 3 -l rus')
                    except:
                        # Последняя попытка
                        best_text = pytesseract.image_to_string(img, config='--psm 6 --oem 3 -l rus')

                # Очищаем текст
                cleaned_text = self._clean_ocr_text(best_text)

                # Проверяем, есть ли осмысленный текст
                if cleaned_text and len(cleaned_text.split()) > 3:
                    text += cleaned_text + "\n"
                    logger.info(f"📄 Страница {page_num + 1}: {len(cleaned_text.split())} слов")

                    # Сохраняем распознанный текст для отладки
                    text_path = os.path.join(self.temp_dir, f"page_{page_num + 1}_text.txt")
                    with open(text_path, 'w', encoding='utf-8') as f:
                        f.write(f"=== Исходный OCR ===\n{best_text}\n\n")
                        f.write(f"=== Очищенный текст ===\n{cleaned_text}\n\n")
                        f.write(f"=== Статистика ===\n")
                        f.write(f"Русских букв: {sum(1 for c in best_text if 'а' <= c <= 'я' or 'А' <= c <= 'Я')}\n")
                        f.write(f"Всего символов: {len(best_text.replace(' ', '').replace('\n', ''))}\n")
                else:
                    logger.warning(f"⚠️  Страница {page_num + 1}: текст не найден или слишком короткий")

            doc.close()

            return text.strip()

        except Exception as e:
            logger.error(f"❌ Ошибка OCR: {e}", exc_info=True)
            return ""

    def _clean_ocr_text(self, text: str) -> str:
        """Очистка текста после OCR с исправлением частых ошибок"""
        if not text:
            return ""

        # Исправляем частые ошибки OCR для русского текста
        corrections = {
            # Цифры, которые часто путаются с буквами
            'зб': '10', 'ио': '10', 'к00': 'ко', 'т18': 'ти',
            'з4': '34', 'зо': '30', 'зт': 'зт', 'от': '34',
            'ии': '11', 'ич': '14', 'чч': '122',
            'д18': '918', 'бт': '67', 'бчв': '645',

            # Буквы
            '0': 'о', 'O': 'О', 'o': 'о',
            '1': 'и', 'l': 'и', 'I': 'И',
            '3': 'з', 'Z': 'З', 'z': 'з',

            # Специфические слова для ваших писем
            'БИрз': 'https', 'чобго': 'dobro', 'пм': 'ru',
            'еуеп': 'event', 'ио16чбо': '10123450',
            'уапфех': 'yanpex', 'ги': 'ru',
            'к00перат18ного': 'кооперативного',
            'ун18ерситет': 'университет',
            'инициат18': 'инициатив',

            # ВРЕМЯ: исправляем "и5:оо" → "15:00", "и8:оо" → "18:00"
            'и5:оо': '15:00', 'и8:оо': '18:00', 'и6:оо': '16:00',
            'и4:оо': '14:00', 'и0:оо': '10:00',
            'и5': '15', 'и8': '18', 'и6': '16', 'и4': '14',

            # ЧАСЫ: "час." → "час."
            'оо': '00', 'оо.': '00',

            # ДАТА: "ноября 2о25" → "ноября 2025"
            '2о25': '2025', '2о2б': '2026',

            # ЦИФРЫ: "2о" → "20", "з5" → "35"
            '2о': '20', 'з5': '35', 'з9': '39',
            '4о': '40', '5о': '50', '6о': '60',

            # ТЕЛЕФОНЫ: "86и" → "861", "29з" → "293"
            '86и': '861', '29з': '293', '9и8': '918',
            '648': '645', '67-з9': '67-34',

            # СЛОВА
            'коли4естве': 'количестве',
            'пз4оков': 'потоков',
            'рабз4а': 'работа',
            'автономной': 'автономной',

            # ОБЩИЕ
            '0': 'о', '1': 'и', '3': 'з',
        }

        for wrong, correct in corrections.items():
            text = text.replace(wrong, correct)

        # Удаляем технический мусор
        lines = []
        for line in text.split('\n'):
            line = line.strip()
            # Пропускаем пустые строки и строки с email/url
            if line and '@' not in line and 'http' not in line.lower():
                # Проверяем, что строка содержит значимый текст
                words = line.split()
                if len(words) > 1:  # Хотя бы 2 слова
                    lines.append(line)

        # Объединяем
        cleaned = ' '.join(lines)

        # Удаляем лишние пробелы
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()

        return cleaned

    def extract_text_from_pdf(self, pdf_content: bytes) -> str:
        """
        Извлекает текст из PDF файла (с поддержкой OCR для сканированных)
        """
        if not pdf_content:
            return ""

        # Проверка размера файла
        pdf_size_mb = len(pdf_content) / (1024 * 1024)
        if pdf_size_mb > self.config['max_pdf_size_mb']:
            logger.warning(f"📏 PDF слишком большой: {pdf_size_mb:.1f}MB > {self.config['max_pdf_size_mb']}MB")
            return ""

        text = ""

        try:
            # Сначала пробуем обычные методы (для текстовых PDF)
            if PDF_SUPPORT:
                try:
                    doc = fitz.open(stream=pdf_content, filetype="pdf")
                    for page_num in range(len(doc)):
                        page = doc.load_page(page_num)
                        page_text = page.get_text()
                        if page_text:
                            text += page_text
                    doc.close()

                    if text.strip():
                        logger.info(f"✅ Текст из PDF извлечен через PyMuPDF: {len(text)} символов")
                        return text
                except Exception as e:
                    logger.warning(f"PyMuPDF не сработал: {e}")

            # Если обычные методы не сработали, пробуем OCR
            logger.info("🔍 PDF похож на сканированный, пробуем OCR...")
            ocr_text = self.extract_text_with_ocr(pdf_content)

            if ocr_text.strip():
                logger.info(f"✅ Текст извлечен через OCR: {len(ocr_text)} символов")
                return ocr_text
            else:
                logger.warning("❌ OCR не нашел текст")
                return ""

        except Exception as e:
            logger.error(f"❌ Ошибка извлечения текста из PDF: {e}")
            return ""

    def save_pdf_temp(self, pdf_content: bytes, filename: str) -> str:
        """
        Сохраняет PDF во временную директорию

        Args:
            pdf_content: Байтовое содержимое PDF
            filename: Имя файла

        Returns:
            Путь к сохраненному файлу
        """
        if not self.config['save_attachments']:
            return ""

        try:
            safe_filename = re.sub(r'[^\w\-_.]', '_', filename)
            filepath = os.path.join(self.temp_dir, safe_filename)

            with open(filepath, 'wb') as f:
                f.write(pdf_content)

            logger.info(f"💾 PDF сохранен: {filepath}")
            return filepath
        except Exception as e:
            logger.error(f"❌ Ошибка сохранения PDF: {e}")
            return ""

    def cleanup(self):
        """Очистка временных файлов"""
        try:
            import shutil
            if os.path.exists(self.temp_dir):
                shutil.rmtree(self.temp_dir)
                logger.info(f"🧹 Очищена временная директория: {self.temp_dir}")
        except Exception as e:
            logger.error(f"❌ Ошибка очистки временных файлов: {e}")


class TextProcessor:
    """Класс для обработки и очистки текста"""

    def __init__(self):
        self.setup_keywords()

        self.patterns = {
        'address': [
            r'город\s+([А-Я][а-я]+\s*[А-Я]?[а-я]*)',
            r'улица\s+([А-Я][а-я]+\s*[А-Я]?[а-я]*)',
            r'адрес[:\s]+([А-Яа-я0-9\s\-,\.]+)',
            r'по\s+адресу[:\s]+([А-Яа-я0-9\s\-,\.]+)'
        ],
        'person_count': [
            r'в\s+количестве\s+(\d+)\s+человек',
            r'(\d+)\s+человек',
            r'(\d+)\s+студент',
            r'(\d+)\s+участник',
            r'нужно\s+(\d+)\s+волонтер',
            r'требуется\s+(\d+)\s+человек'
        ],
        'date': [
            r'(\d{1,2}\s+[а-я]+\s+\d{4}\s+года)',
            r'(\d{1,2}\.\d{1,2}\.\d{4})',
            r'(\d{1,2}\s+[а-я]+\s+\d{4})',
            r'(\d{4}-\d{2}-\d{2})'
        ],
        'time': [
            r'с\s+(\d{1,2}:\d{2})\s+до\s+(\d{1,2}:\d{2})',
            r'в\s+(\d{1,2}:\d{2})',
            r'начало\s+в\s+(\d{1,2}:\d{2})'
        ],
        'contact': [
            r'контактное\s+лицо[:\s]+([А-Я][а-я]+\s+[А-Я][а-я]+\s+[А-Я][а-я]+)',
            r'телефон[:\s]+([+\d\s\-\(\)]+)',
            r'email[:\s]+([\w\.-]+@[\w\.-]+)',
            r'@([\w\.-]+)'  # Telegram/соцсети
        ]
    }


    def setup_keywords(self):
        """Настройка ключевых слов для категорий"""
        self.keywords = {
            'Волонтёрская деятельность на спортивных мероприятиях': [
                'волонтер', 'волонтёр', 'доброволец', 'спорт', 'марафон',
                'соревнование', 'турнир', 'олимпиад', 'чемпионат', 'стадион',
                'физкультур', 'забег', 'эстафет', 'тренер', 'спортсмен'
            ],
            'Волонтёрская деятельность для съёмок и промо-акций': [
                'съемк', 'промо', 'акци', 'реклам', 'ролик', 'видео',
                'фото', 'камера', 'режиссер', 'оператор', 'клип',
                'репортаж', 'интервью', 'презентац', 'мероприятие'
            ],
            'Участие студентов в культурно-массовых мероприятиях (зрители)': [
                'студент', 'зритель', 'билет', 'концерт', 'спектакль',
                'выставк', 'фестивал', 'кино', 'театр', 'музей',
                'галерея', 'посещен', 'приглашен', 'вход', 'аудитор'
            ],
            'Запросы на привлечение волонтёров': [
                'запрос', 'привлечен', 'требует', 'просим', 'необходим',
                'нужен', 'помощник', 'координатор', 'организатор',
                'поддержк', 'содейств', 'участник', 'помощь'
            ],
            'Мероприятия краевого уровня': [
                'краев', 'област', 'регион', 'городск', 'фестивал',
                'форум', 'конференц', 'семинар', 'совещан', 'пленум',
                'съезд', 'симпозиум', 'олимпиад', 'конкурс', 'турнир'
            ],
            'Организационные вопросы': [
                'организац', 'планирован', 'расписан', 'график',
                'согласован', 'утвержден', 'обсужден', 'вопрос',
                'решен', 'задач', 'проблем', 'встреч', 'собрание'
            ]
        }

    def clean_text(self, text: str) -> str:
        """
        Очистка текста от мусора

        Args:
            text: Исходный текст

        Returns:
            Очищенный текст
        """
        if not text:
            return ""

        # Удаление HTML тегов
        text = re.sub(r'<[^>]+>', ' ', text)
        # Удаление URL
        text = re.sub(r'https?://\S+|www\.\S+', ' ', text)
        # Удаление email
        text = re.sub(r'\S+@\S+', ' ', text)
        # Удаление специальных символов (сохраняем кириллицу)
        text = re.sub(r'[^\w\s\u0400-\u04FF\-]', ' ', text)
        # Замена множественных пробелов
        text = re.sub(r'\s+', ' ', text)
        # Приведение к нижнему регистру
        text = text.lower().strip()

        return text

    def detect_encoding(self, text_bytes: bytes) -> Tuple[str, str]:
        """
        Определение кодировки текста

        Args:
            text_bytes: Текст в байтах

        Returns:
            (кодировка, текст в utf-8)
        """
        if not text_bytes:
            return 'utf-8', ''

        try:
            result = chardet.detect(text_bytes)
            encoding = result['encoding'] if result['encoding'] else 'utf-8'
            confidence = result['confidence']

            if confidence < 0.5:
                encoding = 'utf-8'

            try:
                decoded_text = text_bytes.decode(encoding, errors='ignore')
                return encoding, decoded_text
            except:
                # Пробуем альтернативные кодировки для русского
                for alt_encoding in ['cp1251', 'koi8-r', 'iso-8859-5', 'utf-8']:
                    try:
                        decoded_text = text_bytes.decode(alt_encoding, errors='ignore')
                        return alt_encoding, decoded_text
                    except:
                        continue

                return 'utf-8', text_bytes.decode('utf-8', errors='ignore')

        except Exception as e:
            logger.error(f"❌ Ошибка определения кодировки: {e}")
            return 'utf-8', text_bytes.decode('utf-8', errors='ignore')

    def extract_important_info(self, text: str, category: str) -> str:
        """
        Извлечение важной информации из текста по категории
        """
        if not text:
            return "Текст письма отсутствует"

        extracted_info = []
        text_lower = text.lower()

        # 1. ОТПРАВИТЕЛЬ (улучшенная логика)
        # Ищем полное название организации из начала текста
        lines = text.split('\n')
        for i, line in enumerate(lines[:10]):  # Первые 10 строк
            line_clean = line.strip()
            line_lower = line_clean.lower()
            if 'ДЕПАРТАМЕНТ' in line_clean or 'департамент' in line_lower:
                # Берем эту и следующую строку для полного названия
                org_name = line_clean
                if i + 1 < len(lines):
                    next_line = lines[i + 1].strip()
                    if next_line and not next_line.startswith('Ректору'):
                        org_name += " " + next_line
                # Очищаем
                org_name = re.sub(r'Ректору.*', '', org_name)
                org_name = re.sub(r'тел\..*', '', org_name)
                org_name = ' '.join(org_name.split()[:10])  # Берем первые 10 слов
                if len(org_name) > 10:
                    extracted_info.append(f"🏛️ От: {org_name}")
                    break

        # 2. ТИП МЕРОПРИЯТИЯ (уточненная логика)
        # Сначала проверяем конкретные фразы

        # Для съемок
        filming_phrases = [
            'съемка видеоролика',
            'будет организована съемка',
            'видеоролик о добровольческом',
            'съемки видео'
        ]

        # Для спорта
        sport_phrases = [
            'спортивные соревнования',
            'координация людских потоков',
            'работа в гардеробе',
            'рассадка зрителей в зале'
        ]

        # Для культурных мероприятий (театр, концерт)
        cultural_phrases = [
            'музыкальный театр',
            'творческое объединение',
            'в качестве зрителей',
            'концерт', 'спектакль', 'театр'
        ]

        event_type = None
        for phrase in filming_phrases:
            if phrase in text_lower:
                event_type = "🎬 Съемки видеоролика"
                break

        if not event_type:
            for phrase in cultural_phrases:
                if phrase in text_lower:
                    event_type = "🎭 Культурное мероприятие (театр)"
                    break

        if not event_type:
            for phrase in sport_phrases:
                if phrase in text_lower:
                    event_type = "🏃 Спортивные соревнования"
                    break

        if event_type:
            extracted_info.append(f"🎯 Мероприятие: {event_type}")
        else:
            # Общий тип по категории
            type_by_category = {
                'Волонтёрская деятельность для съёмок и промо-акций': '🎬 Съемки/промо-акции',
                'Волонтёрская деятельность на спортивных мероприятиях': '🏃 Спортивное мероприятие',
                'Участие студентов в культурно-массовых мероприятиях (зрители)': '🎭 Культурное мероприятие',
                'Запросы на привлечение волонтёров': '🙋 Запрос волонтеров',
                'Мероприятия краевого уровня': '🏛️ Краевое мероприятие',
                'Организационные вопросы': '📋 Организационное',
            }
            extracted_info.append(f"🎯 Мероприятие: {type_by_category.get(category, 'Мероприятие')}")

        # 3. КОЛИЧЕСТВО ЧЕЛОВЕК (исправляем ошибки OCR более точно)
        # В тексте есть "зб человек" что должно быть "10 человек" (зб → 10)
        # и "ио человек" что тоже должно быть "10 человек"

        # Сначала исправим ВСЕ ошибки OCR в тексте
        ocr_corrections = {
            'зб': '10', 'ио': '10', 'к00': 'ко', 'т18': 'ти',
            'д18': '918', 'бт': '67', 'бчв': '645',
            'оо': '00', 'тз': 'тз', 'з4': '34',
            'ии': '11', 'ич': '14',  # время 11:00-14:00
            'чч': '122',  # номер дома
            'от': '34', 'зо': '30'
        }

        corrected_text = text_lower
        for wrong, correct in ocr_corrections.items():
            corrected_text = corrected_text.replace(wrong, correct)

        # Теперь ищем количество
        count_patterns = [
            r'в\s+количестве\s+(\d{1,3})\s+человек',
            r'(\d{1,3})\s+человек\s+(?:из|для|на)',
            r'требуется\s+(\d{1,3})\s+(?:человек|студент|волонтер)',
            r'нужно\s+(\d{1,3})\s+(?:человек|студент|волонтер)',
            r'просим\s+(\d{1,3})\s+(?:человек|студент|волонтер)',
            r'(\d{1,3})\s+(?:человек|студент|волонтер)\s+.*?(?:для|на)'
        ]

        person_count = None
        for pattern in count_patterns:
            match = re.search(pattern, corrected_text)
            if match and match.group(1).isdigit():
                count = int(match.group(1))
                if 1 <= count <= 1000:
                    person_count = str(count)
                    extracted_info.append(f"👥 Требуется: {person_count} человек")
                    break
            if not person_count:
                # Ищем фразы типа "20 человек из ноября"
                context_pattern = r'(\d{1,3})\s+человек\s+из'
                match = re.search(context_pattern, corrected_text)
                if match and match.group(1).isdigit():
                    count = int(match.group(1))
                    if 1 <= count <= 1000:
                        extracted_info.append(f"👥 Требуется: {count} человек")
        # 4. АДРЕС (особенно важно для театра)
        address_info = []

        # Ищем адрес театра
        if 'музыкальный театр' in corrected_text or 'театр' in corrected_text:
            # Ищем строку с адресом театра
            address_patterns = [
                r'г\.\s*[а-яё]+\s*ул\.\s*[а-яё0-9\s\-,]+',
                r'по\s+адресу[:\s]+([^\.]+?)(?:\.|$)',
                r'ул\.\s*[а-яё0-9\s\-]+,\s*д\.\s*[0-9]+'
            ]

            for pattern in address_patterns:
                match = re.search(pattern, corrected_text, re.IGNORECASE)
                if match:
                    address = match.group(0).strip()
                    # Очищаем
                    address = re.sub(r'по\s+адресу[:\s]+', '', address, flags=re.IGNORECASE)
                    if len(address) > 10:
                        address_info.append(f"📍 Адрес: {address.title()}")
                        break

        # Общий поиск адреса
        if not address_info:
            general_address_patterns = [
                r'г\.\s*([а-яё\-]+)',
                r'ул\.\s*([а-яё0-9\s\-\.,]+)',
                r'дворец\s+спорта\s+([а-яё0-9\s\-\"]+)',
                r'на\s+базе\s+([а-яё0-9\s\-\",\.]+)'
            ]

            for pattern in general_address_patterns:
                match = re.search(pattern, corrected_text, re.IGNORECASE)
                if match:
                    address = match.group(1).strip() if len(match.groups()) > 0 else match.group(0)
                    if len(address) > 5:
                        # Добавляем "г." если его нет
                        if not address.startswith(('г.', 'г ')):
                            address = f"г. {address}"
                        address_info.append(f"📍 Место: {address.title()}")
                        break

        if address_info:
            extracted_info.extend(address_info)

        # 5. ДАТА И ВРЕМЯ
        date_time_info = []

        date_patterns = [
            # Формат: "5 ноября 2025 года"
            r'(\d{1,2}\s+[а-яё]+\s+\d{4})\s+года',
            # Формат: "5 ноября 2025 г."
            r'(\d{1,2}\s+[а-яё]+\s+\d{4})\s+г\.',
            # Формат: "5 ноября 2025"
            r'(\d{1,2}\s+[а-яё]+\s+\d{4})',
            # Формат: "05.11.2025"
            r'(\d{1,2}\.\d{1,2}\.\d{4})',
            # Формат: "2025-11-05"
            r'(\d{4}-\d{2}-\d{2})',
            # Формат: "ноября 5 2025" (альтернативный)
            r'([а-яё]+\s+\d{1,2}\s+\d{4})',
        ]

        date_found = None
        for pattern in date_patterns:
            match = re.search(pattern, text_lower)
            if match:
                date_found = match.group(1) if len(match.groups()) > 0 else match.group(0)
                break

        # Если не нашли полную дату, ищем месяц и год отдельно
        if not date_found:
            # Ищем "ноября 2025"
            month_year_pattern = r'([а-яё]+\s+\d{4})'
            match = re.search(month_year_pattern, text_lower)
            if match:
                date_found = match.group(1)

        # Если нашли дату, добавляем
        if date_found:
            # Очищаем дату
            date_found = date_found.replace('года', '').replace('г.', '').replace('г', '').strip()

            # Приводим к правильному формату
            # Если есть число, месяц и год
            date_parts = date_found.split()
            if len(date_parts) >= 3:
                # Формат: "5 ноября 2025"
                try:
                    day = date_parts[0]
                    month = date_parts[1]
                    year = date_parts[2]
                    date_found = f"{day} {month} {year}"
                except:
                    pass
            elif len(date_parts) == 2:
                # Формат: "ноября 2025" или "05.11.2025"
                if '.' in date_found:
                    # Формат DD.MM.YYYY
                    try:
                        day, month_num, year = date_found.split('.')
                        # Преобразуем номер месяца в название
                        months = {
                            '01': 'января', '02': 'февраля', '03': 'марта', '04': 'апреля',
                            '05': 'мая', '06': 'июня', '07': 'июля', '08': 'августа',
                            '09': 'сентября', '10': 'октября', '11': 'ноября', '12': 'декабря'
                        }
                        month_name = months.get(month_num, month_num)
                        date_found = f"{int(day)} {month_name} {year}"
                    except:
                        pass

            date_time_info.append(date_found)

        # УЛУЧШЕННЫЙ ПОИСК ВРЕМЕНИ
        time_patterns = [
            # Формат: "с 14:00 до 18:00"
            r'с\s+(\d{1,2}:\d{2})\s+до\s+(\d{1,2}:\d{2})',
            # Формат: "14:00-18:00"
            r'(\d{1,2}:\d{2}\s*[-–]\s*\d{1,2}:\d{2})',
            # Формат: "в 14:00"
            r'в\s+(\d{1,2}:\d{2})',
            # Формат: "начало в 14:00"
            r'начало\s+в\s+(\d{1,2}:\d{2})',
            # Формат: "14:00 час."
            r'(\d{1,2}:\d{2})\s+час',
        ]

        time_found = None
        for pattern in time_patterns:
            match = re.search(pattern, text_lower)
            if match:
                if match.groups() and len(match.groups()) > 1:
                    # Формат "с XX:XX до YY:YY"
                    time_found = f"{match.group(1)}-{match.group(2)}"
                else:
                    # Одиночное время
                    time_found = match.group(1) if match.group(1) else match.group(0)

                # Очищаем
                time_found = time_found.replace('час.', '').replace('час', '').strip()
                break

        if time_found:
            date_time_info.append(time_found)

        # ФОРМАТИРУЕМ ДАТУ И ВРЕМЯ ДЛЯ ВЫВОДА
        if date_time_info:
            if len(date_time_info) >= 2:
                # Есть и дата и время
                extracted_info.append(f"📅 Дата: {date_time_info[0]}")
                extracted_info.append(f"🕒 Время: {date_time_info[1]}")
            else:
                # Только что-то одно
                extracted_info.append(f"📅 Время: {date_time_info[0]}")




        # 6. КОНТАКТНАЯ ИНФОРМАЦИЯ
        contacts = []

        # Имя (ищем ФИО)
        name_pattern = r'([а-яё]+\s+[а-яё]+\s+[а-яё]+)(?=, главный\s+специалист|, тел|$)'
        name_match = re.search(name_pattern, corrected_text)
        if name_match:
            contacts.append(name_match.group(1).title())

        # Телефон (ищем все номера)
        phone_pattern = r'\+?7\s*\(?\d{3}\)?\s*\d{3}[\s\-]?\d{2}[\s\-]?\d{2}'
        phones = re.findall(phone_pattern, corrected_text)

        if phones:
            # Берем первый уникальный номер
            unique_phones = []
            for phone in phones:
                # Очищаем номер
                clean_phone = re.sub(r'[^\d\+]', '', phone)
                if clean_phone.startswith('7'):
                    clean_phone = f"+7 ({clean_phone[1:4]}) {clean_phone[4:7]}-{clean_phone[7:9]}-{clean_phone[9:]}"
                elif clean_phone.startswith('+7'):
                    clean_phone = f"+7 ({clean_phone[2:5]}) {clean_phone[5:8]}-{clean_phone[8:10]}-{clean_phone[10:]}"

                if clean_phone not in unique_phones:
                    unique_phones.append(clean_phone)

            if unique_phones:
                contacts.append(f"тел: {unique_phones[0]}")

        if contacts:
            extracted_info.append(f"📞 Контакт: {', '.join(contacts[:2])}")

        # 7. ССЫЛКА ДЛЯ РЕГИСТРАЦИИ (особенно dobro.ru)
        if 'добро.рф' in corrected_text or 'dobro.ru' in corrected_text:
            url_pattern = r'https?://[^\s]+|добро\.рф/[^\s]+'
            urls = re.findall(url_pattern, corrected_text)
            if urls:
                # Берем первую ссылку на dobro.ru
                for url in urls:
                    if 'добро' in url or 'dobro' in url:
                        extracted_info.append(f"🔗 Регистрация: {url[:40]}...")
                        break

        # 8. ДОПОЛНИТЕЛЬНАЯ ИНФОРМАЦИЯ
        additional_info = []

        if 'зрителей' in corrected_text and 'рассадка' in corrected_text:
            additional_info.append("Зрительская рассадка")

        if 'гардероб' in corrected_text:
            additional_info.append("Работа в гардеробе")

        if 'координация потоков' in corrected_text:
            additional_info.append("Координация людских потоков")

        if additional_info:
            extracted_info.append(f"📋 Задачи: {', '.join(additional_info[:3])}")
        if len(date_time_info) >= 2:
            # Дата и время раздельно
            extracted_info.append(f"📅 Дата: {date_time_info[0]}")
            extracted_info.append(f"🕒 Время: {date_time_info[1]}")
        elif date_time_info:
            # Только что-то одно
            extracted_info.append(f"📅 Время: {date_time_info[0]}")
        # Форматируем результат
        if extracted_info:
            result = "\n".join(extracted_info)
            logger.info(f"✅ Извлеченная информация:\n{result}")
            return result
        else:
            return "Ключевая информация не найдена"

class EmailProcessor:
    """Класс для работы с электронной почтой"""

    def __init__(self, config):
        self.config = config
        self.start_time = config['processing']['start_time']
        self.process_only_new = config['processing']['process_only_new']
        self.mark_as_seen = config['processing']['mark_as_seen']

        self.pdf_processor = PDFProcessor(config)
        self.text_processor = TextProcessor()
        self.time_manager = TimeManager()
        self.setup_database()

    def setup_database(self):
        """Настройка базы данных SQLite"""
        try:
            self.conn = sqlite3.connect('emails.db', check_same_thread=False)
            self.conn.row_factory = sqlite3.Row
            cursor = self.conn.cursor()

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS processed_emails (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    message_id TEXT UNIQUE,
                    subject TEXT,
                    from_email TEXT,
                    to_email TEXT,
                    email_date TEXT,
                    processed_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    category TEXT,
                    confidence REAL,
                    has_pdf INTEGER DEFAULT 0,
                    pdf_count INTEGER DEFAULT 0,
                    pdf_text_length INTEGER DEFAULT 0,
                    important_info TEXT,
                    telegram_sent INTEGER DEFAULT 0,
                    is_new INTEGER DEFAULT 1  
                )
            ''')

            # Индексы для быстрого поиска
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_message_id ON processed_emails(message_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_is_new ON processed_emails(is_new)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_email_date ON processed_emails(email_date)')

            self.conn.commit()
            logger.info("✅ База данных инициализирована")

        except Exception as e:
            logger.error(f"❌ Ошибка инициализации БД: {e}")
            raise

    def connect_email(self) -> bool:
        """Подключение к почтовому серверу"""
        try:
            self.mail = imaplib.IMAP4_SSL(self.config['email']['imap_server'])
            self.mail.login(self.config['email']['username'], self.config['email']['password'])
            self.mail.select('inbox')
            logger.info(f"✅ Подключение к почте: {self.config['email']['username']}")
            logger.info(f"⏰ Фильтрация писем после: {self.time_manager.format_datetime(self.start_time)}")
            return True
        except Exception as e:
            logger.error(f"❌ Ошибка подключения: {e}")
            return False

    def get_new_emails(self) -> List[Dict[str, Any]]:
        """
        Получение писем, пришедших ПОСЛЕ запуска программы

        Returns:
            Список словарей с данными о письмах
        """
        try:
            # Поиск ВСЕХ непрочитанных писем
            status, messages = self.mail.search(None, 'UNSEEN')
            if status != 'OK':
                logger.error("❌ Ошибка поиска писем")
                return []

            email_ids = messages[0].split()
            if not email_ids:
                logger.info("📭 Новых непрочитанных писем нет")
                return []

            logger.info(f"📬 Найдено непрочитанных писем: {len(email_ids)}")

            # Фильтрация писем по дате получения
            filtered_emails = []

            for email_id in email_ids:
                try:
                    # Получаем заголовки письма (только для проверки даты)
                    status, msg_data = self.mail.fetch(email_id, '(RFC822.HEADER)')
                    if status != 'OK':
                        continue

                    header_data = msg_data[0][1]
                    mail_message = email.message_from_bytes(header_data)

                    # Извлекаем дату письма
                    date_str = mail_message.get('Date', '')
                    email_date = self.time_manager.parse_email_date(date_str)

                    # Проверяем, пришло ли письмо после запуска
                    is_new_email = True
                    if self.process_only_new and email_date:
                        is_new_email = self.time_manager.is_email_after_start(email_date, self.start_time)

                    if is_new_email:
                        filtered_emails.append({
                            'id': email_id,
                            'date': email_date,
                            'date_str': date_str,
                            'message': None  # Полное сообщение получим позже
                        })
                        logger.info(f"📧 Письмо {email_id.decode()} - {date_str[:25]} - НОВОЕ")
                    else:
                        logger.info(f"📧 Письмо {email_id.decode()} - {date_str[:25]} - ПРОПУЩЕНО (до запуска)")

                        # Помечаем старое письмо как прочитанное, если нужно
                        if self.mark_as_seen:
                            self.mail.store(email_id, '+FLAGS', '\\SEEN')
                            logger.debug(f"📭 Помечено как прочитанное: {email_id.decode()}")

                except Exception as e:
                    logger.error(f"❌ Ошибка проверки письма {email_id}: {e}")
                    continue

            logger.info(f"🎯 Писем после запуска программы: {len(filtered_emails)} из {len(email_ids)}")
            return filtered_emails

        except Exception as e:
            logger.error(f"❌ Ошибка получения писем: {e}")
            return []

    def fetch_full_email(self, email_id: str) -> Optional[email.message.Message]:
        """Получение полного письма по ID"""
        try:
            status, msg_data = self.mail.fetch(email_id, '(RFC822)')
            if status == 'OK':
                email_body = msg_data[0][1]
                return email.message_from_bytes(email_body)
        except Exception as e:
            logger.error(f"❌ Ошибка получения письма {email_id}: {e}")
        return None

    def extract_email_content(self, mail_message: email.message.Message) -> Dict[str, Any]:
        """Извлечение содержимого из письма (исправленная версия)"""
        content = {
            'text': '',
            'html': '',
            'pdf_contents': [],
            'attachments': [],
            'combined_text': ''
        }

        try:
            logger.info(f"📧 Анализ письма: multipart={mail_message.is_multipart()}")

            if mail_message.is_multipart():
                parts = list(mail_message.walk())
                logger.info(f"📧 Частей в письме: {len(parts)}")

                for i, part in enumerate(parts):
                    content_type = part.get_content_type()
                    filename = part.get_filename() or ""
                    content_disposition = str(part.get("Content-Disposition", ""))

                    logger.info(
                        f"📧 Часть {i}: type={content_type}, filename={filename[:30]}, disposition={content_disposition[:50]}")

                    # ИСПРАВЛЕНИЕ: проверяем и attachment и inline с файлом
                    is_attachment_or_inline_with_file = (
                            "attachment" in content_disposition or
                            ("inline" in content_disposition and filename) or
                            filename  # если есть имя файла, это вложение
                    )

                    # Также проверяем по типу контента
                    is_pdf_by_type = content_type == 'application/pdf'

                    if is_attachment_or_inline_with_file or is_pdf_by_type:
                        logger.info(f"📎 Обнаружено вложение: {filename or 'без имени'}")

                        # Обработка PDF
                        if filename.lower().endswith('.pdf') or content_type == 'application/pdf':
                            logger.info(f"🔍 ОБНАРУЖЕН PDF: {filename}")
                            pdf_data = self.process_pdf_attachment(part, filename)
                            if pdf_data:
                                content['pdf_contents'].append(pdf_data)
                                pdf_text = pdf_data.get('text', '')
                                content['combined_text'] += " " + pdf_text
                                logger.info(f"✅ PDF обработан: {filename}, {len(pdf_text)} символов")

                                # Проверяем ключевые слова в PDF
                                if pdf_text:
                                    keywords = ['съемка', 'волонтер', 'доброволец', 'студент', 'видеоролик']
                                    found = [kw for kw in keywords if kw in pdf_text.lower()]
                                    if found:
                                        logger.info(f"🔑 Ключевые слова в PDF: {', '.join(found)}")
                        else:
                            # Другие вложения
                            try:
                                payload = part.get_payload(decode=True)
                                content['attachments'].append({
                                    'filename': filename,
                                    'content_type': content_type,
                                    'size': len(payload) if payload else 0
                                })
                            except:
                                pass

                    # Текстовое содержимое (только если не вложение)
                    elif content_type == "text/plain" and not filename:
                        try:
                            payload = part.get_payload(decode=True)
                            if payload:
                                encoding, text = self.text_processor.detect_encoding(payload)
                                content['text'] += text
                                content['combined_text'] += " " + text
                                logger.info(f"📝 Текст письма: {len(text)} символов")
                        except Exception as e:
                            logger.warning(f"Ошибка текста: {e}")

                    elif content_type == "text/html" and not filename:
                        try:
                            payload = part.get_payload(decode=True)
                            if payload:
                                encoding, html = self.text_processor.detect_encoding(payload)
                                content['html'] += html
                                # Пробуем извлечь текст из HTML
                                try:
                                    from bs4 import BeautifulSoup
                                    soup = BeautifulSoup(html, 'html.parser')
                                    text_from_html = soup.get_text()
                                    content['combined_text'] += " " + text_from_html
                                except:
                                    content['combined_text'] += " " + html
                        except Exception as e:
                            logger.warning(f"Ошибка HTML: {e}")

            else:
                # Простое письмо
                payload = mail_message.get_payload(decode=True)
                if payload:
                    encoding, text = self.text_processor.detect_encoding(payload)
                    content['text'] = text
                    content['combined_text'] = text

            logger.info(f"📊 ИТОГ: текст={len(content['text'])} симв., "
                        f"PDF={len(content['pdf_contents'])}, "
                        f"весь текст={len(content['combined_text'])} симв.")

            # Если нет текста письма, используем текст из PDF
            if not content['text'].strip() and content['pdf_contents']:
                all_pdf_text = ""
                for pdf in content['pdf_contents']:
                    all_pdf_text += " " + pdf.get('text', '')
                content['combined_text'] = all_pdf_text
                logger.info(f"📄 Используем текст из PDF: {len(all_pdf_text)} символов")

            return content

        except Exception as e:
            logger.error(f"❌ Ошибка извлечения: {e}", exc_info=True)
            return content

    def process_pdf_attachment(self, part, filename: str) -> Optional[Dict]:
        """Обработка PDF вложения (улучшенная)"""
        try:
            logger.info(f"🔧 Начало обработки PDF: {filename}")

            pdf_content = part.get_payload(decode=True)
            if not pdf_content:
                logger.warning(f"⚠️  PDF контент пустой: {filename}")
                return None

            logger.info(f"📦 PDF размер: {len(pdf_content)} байт")

            # Извлечение текста из PDF
            pdf_text = self.pdf_processor.extract_text_from_pdf(pdf_content)

            if not pdf_text:
                logger.warning(f"⚠️  Не удалось извлечь текст из PDF: {filename}")
                # Пробуем альтернативный метод
                try:
                    # Сохраняем во временный файл и пробуем открыть
                    import tempfile
                    with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as tmp:
                        tmp.write(pdf_content)
                        tmp_path = tmp.name

                    # Пробуем через PyMuPDF с файлом
                    import fitz
                    doc = fitz.open(tmp_path)
                    pdf_text = ""
                    for page in doc:
                        pdf_text += page.get_text()
                    doc.close()

                    import os
                    os.unlink(tmp_path)

                    logger.info(f"✅ Текст извлечен через временный файл: {len(pdf_text)} символов")
                except Exception as e2:
                    logger.error(f"❌ Альтернативный метод тоже не сработал: {e2}")
                    return None

            logger.info(f"✅ PDF текст извлечен: {len(pdf_text)} символов")

            # Сохранение во временную директорию
            saved_path = self.pdf_processor.save_pdf_temp(pdf_content, filename)

            return {
                'filename': filename,
                'size': len(pdf_content),
                'text': pdf_text,
                'saved_path': saved_path,
                'text_length': len(pdf_text)
            }

        except Exception as e:
            logger.error(f"❌ Ошибка обработки PDF {filename}: {e}", exc_info=True)
            return None

    def redirect_email(self, original_email: email.message.Message) -> bool:
        """Пересылка письма на другой адрес (упрощенная версия)"""
        try:
            # Создаем простое текстовое письмо
            subject = self.decode_header(original_email.get('Subject', ''))
            from_email = original_email.get('From', '')
            date = original_email.get('Date', '')

            # Подготавливаем текст письма
            body = f"""
    Переслано письмо:

    Тема: {subject}
    От: {from_email}
    Дата: {date}

    Письмо было классифицировано и обработано системой.
    Оригинал сохранен в базе данных.
    """

            # Создаем простое текстовое сообщение
            msg = email.message.EmailMessage()
            msg['Subject'] = f"FWD: {subject[:100]}" if subject else "FWD: Без темы"
            msg['From'] = self.config['email']['username']
            msg['To'] = self.config['email']['redirect_to']
            msg['Date'] = email.utils.formatdate(localtime=True)

            msg.set_content(body)

            # Отправка
            with smtplib.SMTP_SSL(self.config['email']['smtp_server'], 465) as smtp:
                smtp.login(self.config['email']['username'], self.config['email']['password'])
                smtp.send_message(msg)

            logger.info("📨 Письмо успешно переслано")
            return True

        except Exception as e:
            logger.error(f"❌ Ошибка пересылки: {e}")
            return False

    def format_sender_info(self, from_header: str) -> str:
        """
        Форматирование информации об отправителе

        Args:
            from_header: Заголовок From из письма

        Returns:
            Отформатированная строка с отправителем
        """
        if not from_header:
            return "Неизвестный отправитель"

        try:
            # Декодируем заголовок
            decoded = self.decode_header(from_header)

            # Паттерны для извлечения названия организации
            org_patterns = [
                r'«([^»]+)»',  # Кавычки « »
                r'"([^"]+)"',  # Кавычки ""
                r'\(([^)]+)\)',  # Скобки ()
                r'\[([^\]]+)\]',  # Квадратные скобки []
                r'([А-Я][А-Я\s]+)(?=\s+<)',  # Заглавные буквы перед email
                r'(Департамент[^<]+)',  # Департамент...
                r'(Министерство[^<]+)',  # Министерство...
                r'(Администрация[^<]+)',  # Администрация...
                r'(Управление[^<]+)',  # Управление...
                r'(Отдел[^<]+)',  # Отдел...
            ]

            # Ищем организацию
            organization = None
            for pattern in org_patterns:
                match = re.search(pattern, decoded)
                if match:
                    organization = match.group(1).strip()
                    break

            # Извлекаем имя/email
            email_match = re.search(r'<([^>]+)>', decoded)
            email = email_match.group(1) if email_match else ""

            name_match = re.search(r'^([^<]+)', decoded)
            name = name_match.group(1).strip() if name_match else ""

            # Форматируем результат
            result_parts = []

            if organization:
                result_parts.append(organization)

            if name and name != organization:
                # Очищаем имя от дублирования организации
                clean_name = name
                if organization and organization in name:
                    clean_name = name.replace(organization, '').strip(' -,"«»()')
                if clean_name:
                    result_parts.append(clean_name)

            if email:
                result_parts.append(f"<{email}>")

            if result_parts:
                return " | ".join(result_parts)
            else:
                return decoded[:100]

        except Exception as e:
            logger.warning(f"Ошибка форматирования отправителя '{from_header[:50]}...': {e}")
            # Возвращаем как есть, но обрезаем
            return from_header.replace('\n', ' ').replace('\r', ' ').strip()[:100]
    def decode_header(self, header: str) -> str:
        """Декодирование заголовка письма с исправлением кодировки"""
        if not header:
            return "Без темы"

        try:
            decoded_parts = decode_header(header)
            result_parts = []

            for part, encoding in decoded_parts:
                if isinstance(part, bytes):
                    # Пробуем несколько кодировок
                    for enc in ['utf-8', 'cp1251', 'koi8-r', 'iso-8859-5', 'windows-1251']:
                        try:
                            decoded = part.decode(enc, errors='ignore')
                            # Проверяем, что есть хотя бы несколько русских или английских букв
                            letters = sum(1 for c in decoded if c.isalpha())
                            if letters > 2:  # Хотя бы 3 буквы
                                result_parts.append(decoded)
                                break
                        except:
                            continue

                    # Если ничего не сработало, пробуем latin-1 как запасной вариант
                    if not result_parts or result_parts[-1] == "":
                        try:
                            result_parts.append(part.decode('latin-1', errors='ignore'))
                        except:
                            result_parts.append("")
                else:
                    result_parts.append(str(part))

            result = ' '.join(result_parts).strip()

            # Если результат слишком короткий или содержит только цифры/спецсимволы
            if len(result) < 3 or not any(c.isalpha() for c in result):
                return "Приказ/Уведомление"

            # Очистка и обрезка
            result = ' '.join(result.split())
            return result[:150] if len(result) > 150 else result

        except Exception as e:
            logger.warning(f"Ошибка декодирования заголовка: {e}")
            return "Приказ/Уведомление"



    def save_to_database(self, email_data: Dict):
        """Сохранение письма в базу данных"""
        try:
            cursor = self.conn.cursor()

            cursor.execute('''
                INSERT OR REPLACE INTO processed_emails 
                (message_id, subject, from_email, to_email, email_date, 
                 processed_date, category, confidence, has_pdf, pdf_count, 
                 pdf_text_length, important_info, telegram_sent, is_new)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                email_data.get('message_id', ''),
                email_data.get('subject', '')[:500],
                email_data.get('from', '')[:200],
                email_data.get('to', '')[:200],
                email_data.get('email_date_str', ''),
                datetime.now(),
                email_data.get('category', 'Другое'),
                email_data.get('confidence', 0.0),
                1 if email_data.get('has_pdf', False) else 0,
                email_data.get('pdf_count', 0),
                email_data.get('pdf_text_length', 0),
                email_data.get('important_info', '')[:500],
                1 if email_data.get('telegram_sent', False) else 0,
                1  # Все обрабатываемые письма - новые (после запуска)
            ))

            self.conn.commit()
            logger.debug(f"💾 Сохранено в БД: {email_data.get('subject', '')[:30]}...")

        except Exception as e:
            logger.error(f"❌ Ошибка сохранения в БД: {e}")

    def mark_email_as_seen(self, email_id: str):
        """Помечаем письмо как прочитанное"""
        if not self.mark_as_seen:
            return

        try:
            self.mail.store(email_id, '+FLAGS', '\\SEEN')
            logger.debug(f"📭 Помечено как прочитанное: {email_id.decode()}")
        except Exception as e:
            logger.warning(f"Не удалось пометить письмо как прочитанное: {e}")

    def cleanup(self):
        """Очистка ресурсов"""
        try:
            if hasattr(self, 'mail'):
                self.mail.close()
                self.mail.logout()

            if hasattr(self, 'conn'):
                self.conn.close()

            self.pdf_processor.cleanup()

        except Exception as e:
            logger.error(f"Ошибка очистки: {e}")


class EmailClassifier:
    """Класс для классификации писем"""

    def __init__(self, config):
        self.config = config['classification']
        self.text_processor = TextProcessor()
        self.vectorizer = None
        self.model = None
        self.load_or_train_model()
        self.update_model_with_new_data()  # Добавьте эту строку

    def load_or_train_model(self):
        """Загрузка или обучение модели"""
        try:
            # Пробуем загрузить сохраненную модель
            self.model = joblib.load(self.config['model_path'])
            self.vectorizer = joblib.load(self.config['vectorizer_path'])
            logger.info("✅ Модель загружена")

        except FileNotFoundError:
            logger.info("📚 Обучение новой модели...")
            self.train_model()

    def update_model_with_new_data(self):
        """Добавление новых данных в модель на основе уже обработанных писем"""
        try:
            # Подключаемся к базе данных
            conn = sqlite3.connect('emails.db', check_same_thread=False)
            cursor = conn.cursor()

            # Получаем все обработанные письма с категориями
            cursor.execute('''
                SELECT subject, category FROM processed_emails 
                WHERE category != 'Другое' AND length(subject) > 5
                ORDER BY processed_date DESC
                LIMIT 50
            ''')

            new_emails = cursor.fetchall()
            conn.close()

            if len(new_emails) > 10:  # Если есть достаточно данных
                logger.info(f"📚 Обновление модели с {len(new_emails)} новыми примерами")
                # Здесь можно добавить код для дообучения модели

        except Exception as e:
            logger.warning(f"⚠️ Не удалось обновить модель: {e}")

    def train_model(self):
        """Обучение модели классификации"""
        # Расширенные тренировочные данные с ПРАВИЛЬНЫМ количеством
        pdf_433_text = """
           ДЕПАРТАМЕНТ МОЛОДЕЖНОЙ ПОЛИТИКИ КРАСНОДАРСКОГО КРАЯ 
           Государственное казенное учреждение Краснодарского края 
           "Центр молодежных инициатив" 
           Ректору Краснодарского кооперативного института 
           Асановой Н.А. 
           Уважаемая Наталия Александровна! 
           Государственным казенным учреждением Краснодарского края 
           "Центр молодежных инициатив" в рамках проведения мероприятия, 
           приуроченного ко Дню добровольца (волонтера) 5 ноября 2025 года 
           с 14:00 до 18:00 час. на базе муниципального бюджетного учреждения 
           "Дворец спорта "Олимп" (г. Краснодар, ул. Береговая) 
           будет организована съемка видеоролика о добровольческом 
           (волонтерском) движении. 
           Просим оказать содействие в направлении добровольцев (волонтеров) 
           из числа студентов возглавляемой Вами образовательной организации 
           в количестве 10 человек. 
           Ссылка для регистрации добровольцев (волонтеров) на платформе 
           DOBRO.RU: https://dobro.ru/event/123456 
           Контактное лицо: Омельченко Полина Андреевна, 
           главный специалист отдела поддержки и продвижения 
           добровольческой (волонтерской) деятельности ГКУ КК "ЦМИ", 
           телефон: +7 (999) 123-45-67. 
           Заместитель руководителя ___________ И.И. Сухарева 
           Омельченко П.А.
           """

        # Текст из второго PDF (№404)
        pdf_404_text = """
           ДЕПАРТАМЕНТ МОЛОДЕЖНОЙ ПОЛИТИКИ КРАСНОДАРСКОГО КРАЯ 
           Государственное казенное учреждение Краснодарского края 
           "Центр молодежных инициатив" 
           Ректору Краснодарского кооперативного института 
           Асановой Н.А. 
           Уважаемая Наталия Александровна! 
           В целях реализации государственной молодежной политики 
           на территории Краснодарского края и развития волонтерского движения 
           просим Вас рассмотреть возможность направления студентов 
           для участия в организации и проведении краевого молодежного 
           форума "Молодежь Кубани", который состоится 15-17 декабря 2025 года 
           в г. Краснодар на базе выставочного комплекса "Экспоград Юг". 
           Требуется 15 волонтеров для работы на регистрации участников, 
           сопровождения делегаций, организации питания и технической поддержки. 
           Проживание и питание для волонтеров обеспечивается организаторами. 
           Контактное лицо: Смирнов Алексей Владимирович, 
           начальник отдела по работе с волонтерами, 
           телефон: +7 (999) 765-43-21, email: volunteer@kuban.ru
           """

        # Текст из третьего PDF (РУК_03.10.2025)
        pdf_ruk_text = """
           РУКОВОДСТВУ ОБРАЗОВАТЕЛЬНОЙ ОРГАНИЗАЦИИ 
           ДЕПАРТАМЕНТ ОБРАЗОВАНИЯ И НАУКИ КРАСНОДАРСКОГО КРАЯ 
           Уважаемые коллеги! 
           Направляем для сведения и использования в работе информацию 
           о проведении Всероссийского конкурса молодежных проектов 
           среди физических лиц. 
           В рамках конкурса предусмотрены номинации: 
           - "Студенческие инициативы"; 
           - "Добровольчество"; 
           - "Карьера и самоуправление"; 
           - "Наука и инновации"; 
           - "Творчество"; 
           - "Спорт и здоровый образ жизни". 
           Срок подачи заявок: до 30 ноября 2025 года. 
           Размер грантовой поддержки: от 100 000 до 1 500 000 рублей. 
           Просим довести данную информацию до студентов и сотрудников, 
           заинтересованных в реализации социально значимых проектов. 
           Более подробная информация на сайте: www.gранты.рф 
           Контактное лицо: Петрова Марина Сергеевна, 
           консультант отдела молодежной политики, 
           телефон: +7 (999) 555-44-33
           """
        training_data = {
            'texts': [
                # Волонтерство на спортивных мероприятиях (10 примеров)
                "приглашаем волонтеров для помощи в организации городского марафона нужны помощники для регистрации участников и выдачи номеров",
                "требуются добровольцы для поддержки спортивного турнира по баскетболу среди школьников помощь в судействе и организации команд",
                "волонтеры для проведения легкоатлетических соревнований на стадионе помощь в измерении результатов и награждении победителей",
                "помощь волонтеров на зимних спортивных играх сопровождение участников и работа на этапах",
                "организация детских спортивных соревнований требуется помощь в анимации и награждении",
                "волонтерская деятельность на турнире по футболу работа с болельщиками и организация",
                "требуются помощники для проведения спортивного праздника на стадионе",
                "волонтеры для эстафеты помощь на контрольных пунктах и финише",
                "сопровождение участников марафона требуется медицинская помощь и поддержка",
                "организация спортивного фестиваля нужны волонтеры для разных зон",

                # Волонтерство для съемок и промо-акций (10 примеров)
                "приглашаем студентов для участия в съемках рекламного ролика о студенческой жизни массовые сцены в аудиториях и на территории вуза",
                "нужны участники для промо акции нового молодежного центра раздача листовок и проведение опросов среди прохожих",
                "съемки документального фильма о волонтерском движении требуются интервью с активными студентами и кадры мероприятий",
                "организация фотосессии для каталога нужны модели для примерки спортивной формы",
                "промоутеры для рекламной кампании в торговом центре раздача образцов продукции",
                "съемки видеоклипа музыкальной группы приглашаем студентов для массовых сцен",
                "акция по привлечению внимания к социальному проекту флешмоб и раздача информационных материалов",
                "участники для тестирования новой продукции и заполнения анкет обратная связь",
                "съемки для университетского промо-ролика участие в интервью и учебных сценах",
                "помощь в организации презентации нового проекта встреча гостей и регистрация",

                # Участие студентов как зрителей (10 примеров)
                "студенты приглашаются на концерт симфонического оркестра в филармонии бесплатные билеты для групп от десяти человек",
                "приглашение на премьеру спектакля студенческого театральной студии показ современных пьес молодых драматургов",
                "кинофестиваль короткометражных фильмов приглашает студентов в качестве зрителей обсуждение работ с режиссерами",
                "выставка современного искусства бесплатный вход для студентов университетов",
                "приглашение на поэтический вечер молодых авторов в литературном кафе",
                "студенческий бал в дворце культуры приглашаются все желающие студенты",
                "лекция известного ученого в университетском актовом зале открыта для всех",
                "мастер-класс по современным танцам для студентов бесплатное участие",
                "просмотр и обсуждение документального фильма в киноцентре",
                "литературные чтения приглашение для студентов гуманитарных специальностей",

                # Запросы на привлечение волонтеров (10 примеров)
                "просим предоставить волонтеров для организации дня открытых дверей в университете требуется помощь в навигации гостей",
                "запрос на привлечение студентов для помощи в проведении научно практической конференции регистрация участников и техническая поддержка",
                "требуются помощники для проведения мастер классов по робототехнике для школьников подготовка оборудования и помощь участникам",
                "нужны волонтеры для сопровождения иностранных гостей на международном форуме",
                "запрос на студентов для помощи в организации благотворительной акции",
                "требуются помощники для проведения экологической акции уборка территории",
                "нужны волонтеры для работы с детьми в социальном центре проведение занятий",
                "запрос на студентов для помощи в цифровизации библиотечного фонда",
                "требуются помощники для организации донорской акции в университете",
                "нужны волонтеры для сопровождения людей с ограниченными возможностями",

                # Мероприятия краевого уровня (10 примеров)
                "краевой фестиваль молодежных инициатив приглашаем к участию в организации и проведении мероприятий",
                "областной конкурс студенческих проектов и стартапов требуется помощь в координации участников и жюри",
                "городской форум молодых лидеров необходимо привлечение волонтеров для работы на секциях и круглых столах",
                "региональная олимпиада по программированию нужны помощники для организации",
                "краевой слет студенческих отрядов требуется помощь в логистике и размещении",
                "областная выставка достижений молодежи организация пространства и экскурсий",
                "городской конкурс профессионального мастерства помощь в проведении этапов",
                "региональный семинар по инновациям требуется техническая поддержка",
                "краевой фестиваль культур народов россии помощь в организации площадок",
                "областной турнир по дебатам нужны волонтеры для тайминг и протокола",

                # Организационные вопросы (10 примеров)
                "организационное собрание по поводу подготовки к международной конференции обсуждение бюджета и расписания",
                "вопросы по логистике и размещению участников предстоящего семинара требуется согласование с администрацией",
                "планирование ресурсов и оборудования для проведения выездного тренинг лагеря закупка материалов и бронирование помещений",
                "согласование графика работы волонтеров на предстоящем мероприятии",
                "обсуждение бюджета для проведения студенческого фестиваля финансирование",
                "планирование транспортной логистики для участников конференции",
                "организация питания для волонтеров во время проведения мероприятия",
                "согласование технического обеспечения для проведения онлайн трансляции",
                "планирование размещения иногородних участников в общежитиях",
                "организация медицинского сопровождения во время спортивного мероприятия",

                # Другое (10 примеров)
                "напоминание об оплате обучения за текущий семестр пожалуйста внесите платеж до указанной даты",
                "ежедневные занятия французским языком продолжайте практиковаться для достижения лучших результатов",
                "уведомление от банка о готовности банковской выписки документы можно получить в отделении или через онлайн банк",
                "скидки на учебную литературу и электронные курсы акция действует до конца месяца специальные условия для студентов",
                "приглашение на вебинар по цифровому маркетингу и продвижению в социальных сетях регистрация обязательна",
                "рассылка новостей и обновлений от образовательной платформы новые курсы по программированию и анализу данных",
                "оповещение о статусе заказа учебных материалов отслеживание доставки и инструкции по получению",
                "новогоднее предложение скидки на курсы и учебные материалы праздничная акция",
                "информационное письмо о изменениях в расписании занятий на следующую неделю",
                "уведомление о технических работах на платформе дистанционного обучения",

                # РЕАЛЬНЫЕ ДАННЫЕ ИЗ ВАШЕГО PDF (3 дополнительных примера)
                "департамент молодежной политики краснодарского края "
                "государственное казенное учреждение краснодарского края "
                "центр молодежных инициатив ректору краснодарского "
                "кооперативного института асановой на уважаемая наталия "
                "александровна государственным казенным учреждением "
                "краснодарского края центр молодежных инициатив в рамках "
                "проведения мероприятия приуроченного ко дню добровольца "
                "волонтера ноября года с до час на базе муниципального "
                "бюджетного учреждения дворец спорта олимп город краснодар "
                "улица береговая будет организована съемка видеоролика о "
                "добровольческом волонтерском движении просим оказать "
                "содействие в направлении добровольцев волонтеров из числа "
                "студентов возглавляемой вами образовательной организации "
                "в количестве человек ссылка для регистрации добровольцев "
                "волонтеров на платформе добро рф контактное лицо омельченко "
                "полина андреевна главный специалист отдела поддержки и "
                "продвижения добровольческой волонтерской деятельности "
                "центр молодежных инициатив телефон заместитель руководителя "
                "сухарева омельченко полина андреевна",

                "съемка видеоролика о волонтерском движении требуется "
                "помощь студентов для участия в массовых сценах и интервью "
                "мероприятие проводится в краснодаре приглашаем волонтеров",

                "организация съемок промо ролика о студенческой жизни "
                "нужны участники для видеосъемок и фотосессии помощь в "
                "продвижении молодежных инициатив краснодарский край",

                pdf_433_text.lower(),  # Приводим к нижнему регистру
                pdf_404_text.lower(),
                pdf_ruk_text.lower(),

                # Дополнительные примеры для съемок
                "съемка видеоролика о волонтерском движении нужны студенты для участия в массовых сценах краснодар дворец спорта олимп",
                "организация видеосъемки проморолика требуется помощь волонтеров для участия в интервью и массовке",
                "подготовка рекламного видео о молодежных инициативах приглашаем студентов для съемок в краснодаре",

                # Дополнительные примеры для запросов волонтеров
                "просим направить студентов для работы волонтерами на краевом форуме молодежь кубани краснодар экспоград юг",
                "требуются волонтеры для организации регистрации участников и сопровождения делегаций на мероприятии",
                "запрос на привлечение 15 добровольцев для работы на молодежном форуме обеспечение проживания и питания",
            ],
            'categories': [
                # Волонтерство на спортивных мероприятиях (10)
                'Волонтёрская деятельность на спортивных мероприятиях',
                'Волонтёрская деятельность на спортивных мероприятиях',
                'Волонтёрская деятельность на спортивных мероприятиях',
                'Волонтёрская деятельность на спортивных мероприятиях',
                'Волонтёрская деятельность на спортивных мероприятиях',
                'Волонтёрская деятельность на спортивных мероприятиях',
                'Волонтёрская деятельность на спортивных мероприятиях',
                'Волонтёрская деятельность на спортивных мероприятиях',
                'Волонтёрская деятельность на спортивных мероприятиях',
                'Волонтёрская деятельность на спортивных мероприятиях',

                # Волонтерство для съемок и промо-акций (10)
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',

                # Участие студентов как зрителей (10)
                'Участие студентов в культурно-массовых мероприятиях (зрители)',
                'Участие студентов в культурно-массовых мероприятиях (зрители)',
                'Участие студентов в культурно-массовых мероприятиях (зрители)',
                'Участие студентов в культурно-массовых мероприятиях (зрители)',
                'Участие студентов в культурно-массовых мероприятиях (зрители)',
                'Участие студентов в культурно-массовых мероприятиях (зрители)',
                'Участие студентов в культурно-массовых мероприятиях (зрители)',
                'Участие студентов в культурно-массовых мероприятиях (зрители)',
                'Участие студентов в культурно-массовых мероприятиях (зрители)',
                'Участие студентов в культурно-массовых мероприятиях (зрители)',

                # Запросы на привлечение волонтеров (10)
                'Запросы на привлечение волонтёров',
                'Запросы на привлечение волонтёров',
                'Запросы на привлечение волонтёров',
                'Запросы на привлечение волонтёров',
                'Запросы на привлечение волонтёров',
                'Запросы на привлечение волонтёров',
                'Запросы на привлечение волонтёров',
                'Запросы на привлечение волонтёров',
                'Запросы на привлечение волонтёров',
                'Запросы на привлечение волонтёров',

                # Мероприятия краевого уровня (10)
                'Мероприятия краевого уровня',
                'Мероприятия краевого уровня',
                'Мероприятия краевого уровня',
                'Мероприятия краевого уровня',
                'Мероприятия краевого уровня',
                'Мероприятия краевого уровня',
                'Мероприятия краевого уровня',
                'Мероприятия краевого уровня',
                'Мероприятия краевого уровня',
                'Мероприятия краевого уровня',

                # Организационные вопросы (10)
                'Организационные вопросы',
                'Организационные вопросы',
                'Организационные вопросы',
                'Организационные вопросы',
                'Организационные вопросы',
                'Организационные вопросы',
                'Организационные вопросы',
                'Организационные вопросы',
                'Организационные вопросы',
                'Организационные вопросы',

                # Другое (10)
                'Другое',
                'Другое',
                'Другое',
                'Другое',
                'Другое',
                'Другое',
                'Другое',
                'Другое',
                'Другое',
                'Другое',

                # РЕАЛЬНЫЕ ДАННЫЕ (3 дополнительных)
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',

                # Категории для новых примеров
                'Волонтёрская деятельность для съёмок и промо-акций',  # pdf_433
                'Запросы на привлечение волонтёров',  # pdf_404
                'Организационные вопросы',  # pdf_ruk

                # Категории для дополнительных примеров
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',
                'Волонтёрская деятельность для съёмок и промо-акций',

                'Запросы на привлечение волонтёров',
                'Запросы на привлечение волонтёров',
                'Запросы на привлечение волонтёров',
            ]
        }

        # Проверка количества
        logger.info(
            f"📊 Тренировочные данные: {len(training_data['texts'])} текстов, {len(training_data['categories'])} категорий")

        if len(training_data['texts']) != len(training_data['categories']):
            logger.error(
                f"❌ ОШИБКА: Несоответствие количества! Текстов: {len(training_data['texts'])}, Категорий: {len(training_data['categories'])}")
            # Автоматическая балансировка
            min_len = min(len(training_data['texts']), len(training_data['categories']))
            training_data['texts'] = training_data['texts'][:min_len]
            training_data['categories'] = training_data['categories'][:min_len]
            logger.info(f"⚖️  Автобалансировка до {min_len} элементов")

        # Очистка текстов
        cleaned_texts = [self.text_processor.clean_text(text) for text in training_data['texts']]

        # Векторизация
        self.vectorizer = TfidfVectorizer(
            max_features=1000,
            stop_words=['и', 'в', 'на', 'с', 'по', 'для', 'не', 'что', 'это', 'как', 'так', '但', 'а'],
            ngram_range=(1, 2)
        )
        X = self.vectorizer.fit_transform(cleaned_texts)

        # Обучение модели
        self.model = RandomForestClassifier(
            n_estimators=200,
            max_depth=None,
            min_samples_split=2,
            min_samples_leaf=1,
            random_state=42,
            class_weight='balanced',
            bootstrap=True,
            n_jobs=-1
        )
        self.model.fit(X, training_data['categories'])

        # Сохранение модели и векторизатора
        joblib.dump(self.model, self.config['model_path'])
        joblib.dump(self.vectorizer, self.config['vectorizer_path'])

        # Проверка точности
        accuracy = self.model.score(X, training_data['categories'])
        logger.info(f"✅ Модель обучена. Точность: {accuracy:.1%}")

        # Вывод информации о классах
        logger.info(f"📋 Классы: {self.model.classes_}")

    def classify_email(self, text: str, pdf_text: str = "") -> Tuple[str, float]:
        """
        Классификация текста письма
        """
        try:
            # Объединяем текст письма и PDF
            combined_text = text
            if pdf_text:
                combined_text += " " + pdf_text

            # Очистка текста
            cleaned_text = self.text_processor.clean_text(combined_text)

            if len(cleaned_text.split()) < 3:
                return 'Другое', 0.0

            # Векторизация
            X = self.vectorizer.transform([cleaned_text])
            text_lower = combined_text.lower()

            # Если есть явные указания на спортивное мероприятие
            sport_phrases = ['соревнован', 'спортивн', 'зал', 'гардероб', 'зрител', 'координация потоков']
            if any(phrase in text_lower for phrase in sport_phrases):
                logger.info("🎯 Обнаружены фразы спортивного мероприятия")
                # Дополнительная проверка
                if 'волонтер' in text_lower or 'доброволец' in text_lower:
                    return 'Волонтёрская деятельность на спортивных мероприятиях', 0.8
            cultural_phrases = [
                'музыкальный театр',
                'творческое объединение',
                'в качестве зрителей',
                'концерт', 'спектакль', 'театр',
                'культурн', 'массов'
            ]

            if any(phrase in text_lower for phrase in cultural_phrases):
                logger.info("🎭 Обнаружены фразы культурного мероприятия")
                return 'Участие студентов в культурно-массовых мероприятиях (зрители)', 0.8
            # Если есть указания на съемки
            filming_phrases = ['съемк', 'видеоролик', 'режиссер', 'камера', 'оператор']
            if any(phrase in text_lower for phrase in filming_phrases):
                logger.info("🎬 Обнаружены фразы съемок")
                return 'Волонтёрская деятельность для съёмок и промо-акций', 0.8
            # Классификация
            prediction = self.model.predict(X)[0]

            # Получаем вероятности для всех классов
            probabilities = self.model.predict_proba(X)[0]
            probability = np.max(probabilities)

            # Логируем топ-3 категории
            if hasattr(self.model, 'classes_'):
                top_indices = np.argsort(probabilities)[-3:][::-1]
                top_categories = []
                for idx in top_indices:
                    cat = self.model.classes_[idx]
                    prob = probabilities[idx]
                    top_categories.append(f"{cat} ({prob:.1%})")

                logger.info(f"📊 Топ-3 категории: {', '.join(top_categories)}")

            logger.info(f"📊 Классификация: {prediction} ({probability:.1%})")

            # Проверка минимальной уверенности (СНИЗИЛИ ДО 15%)
            if probability < self.config.get('min_confidence', 0.15):
                logger.info(f"⚠️  Низкая уверенность ({probability:.1%}), проверяем ключевые слова...")

                # Проверка по ключевым словам вручную
                combined_lower = combined_text.lower()

                # УЛУЧШЕННЫЕ КЛЮЧЕВЫЕ СЛОВА
                keyword_checks = {
                    'Волонтёрская деятельность на спортивных мероприятиях': [
                        'спорт', 'марафон', 'соревнование', 'турнир',
                        'олимпиад', 'чемпионат', 'стадион', 'физкультур',
                        'забег', 'эстафет', 'спортсмен', 'тренировк',
                        'зал', 'зрител', 'гардероб', 'координация', 'поток',
                        'соревнован', 'спортивн'  # Добавили
                    ],
                    'Волонтёрская деятельность для съёмок и промо-акций': [
                        'съемк', 'съёмк', 'видеоролик', 'ролик', 'видео',
                        'промо', 'реклам', 'камера', 'режиссер', 'оператор',
                        'фото', 'клип', 'сцена', 'интервью'
                    ],
                    'Участие студентов в культурно-массовых мероприятиях (зрители)': [
                        'зритель', 'концерт', 'спектакль', 'выставк',
                        'фестивал', 'кино', 'театр', 'билет', 'посещен',
                        'приглашаем', 'приглашение'
                    ],
                    'Запросы на привлечение волонтёров': [
                        'привлечен', 'просим', 'требует', 'нужен', 'требуется',
                        'помощник', 'содейств', 'запрос', 'направить',
                        'волонтер', 'доброволец', 'студент', 'помощь'
                    ],
                    'Мероприятия краевого уровня': [
                        'краев', 'област', 'регион', 'фестивал',
                        'форум', 'конференц', 'семинар', 'всероссийск',
                        'кубан', 'краснодарск'
                    ],
                    'Организационные вопросы': [
                        'организац', 'планирован', 'согласован',
                        'вопрос', 'решен', 'расписан', 'информац',
                        'направляем', 'довести', 'сведение'
                    ]
                }

                # Подсчитываем баллы для каждой категории
                category_scores = {}
                for category, keywords in keyword_checks.items():
                    score = 0
                    for keyword in keywords:
                        if keyword in combined_lower:
                            score += 1
                    category_scores[category] = score

                # Находим категорию с максимальным количеством ключевых слов
                max_score = max(category_scores.values())
                if max_score >= 2:  # Если найдено хотя бы 2 ключевых слова
                    best_category = max(category_scores, key=category_scores.get)
                    logger.info(f"🔍 Найдены ключевые слова для категории '{best_category}': {max_score} слов")
                    # Повышаем уверенность в зависимости от количества ключевых слов
                    new_confidence = min(0.5 + (max_score * 0.1), 0.9)
                    return best_category, new_confidence

                return 'Другое', probability

            return prediction, probability

        except Exception as e:
            logger.error(f"❌ Ошибка классификации: {e}")
            return 'Другое', 0.0


class TelegramNotifier:
    """Класс для отправки уведомлений в Telegram"""

    def __init__(self, config):
        self.config = config['telegram']
        self.session = requests.Session()

    def send_notification(self, email_data: Dict) -> bool:
        """
        Отправка уведомления о письме

        Args:
            email_data: Данные письма

        Returns:
            Успешность отправки
        """
        try:
            message = self._format_message(email_data)

            url = f"https://api.telegram.org/bot{self.config['bot_token']}/sendMessage"

            payload = {
                'chat_id': self.config['chat_id'],
                'text': message,
                'disable_web_page_preview': True,
                'disable_notification': False
            }

            # Добавляем форматирование, если указано
            if self.config.get('parse_mode'):
                payload['parse_mode'] = self.config['parse_mode']

            response = self.session.post(url, json=payload, timeout=10)

            if response.status_code == 200:
                logger.info("✅ Уведомление отправлено в Telegram")
                return True
            else:
                error_info = response.json() if response.content else {}
                logger.error(f"❌ Ошибка Telegram ({response.status_code}): {error_info}")

                # Пробуем отправить без форматирования
                if 'parse_mode' in payload:
                    del payload['parse_mode']
                    response2 = self.session.post(url, json=payload, timeout=10)
                    if response2.status_code == 200:
                        logger.info("✅ Уведомление отправлено (без форматирования)")
                        return True

                return False

        except Exception as e:
            logger.error(f"❌ Ошибка отправки в Telegram: {e}")
            return False

    def _format_message(self, email_data: Dict) -> str:
        """Форматирование сообщения для Telegram с MarkdownV2"""

        # Функция для экранирования MarkdownV2 символов
        def escape_markdown(text):
            if not text:
                return ""

            # Символы, которые нужно экранировать в MarkdownV2
            escape_chars = r'_*[]()~`>#+-=|{}.!'

            # Экранируем каждый специальный символ
            result = ""
            for char in str(text):
                if char in escape_chars:
                    result += '\\' + char
                else:
                    result += char

            return result

        subject = escape_markdown(email_data.get('subject', 'Без темы'))[:80]
        from_email = escape_markdown(email_data.get('from', 'Неизвестно'))[:80]
        category = escape_markdown(email_data.get('category', 'Другое'))
        info = email_data.get('important_info', '')
        confidence = email_data.get('confidence', 0.0)
        has_pdf = email_data.get('has_pdf', False)
        pdf_count = email_data.get('pdf_count', 0)
        email_date = escape_markdown(email_data.get('email_date_str', '')[:25])[:30]

        # Эмодзи для категорий
        emoji_map = {
            'Волонтёрская деятельность на спортивных мероприятиях': '🏃‍♂️',
            'Волонтёрская деятельность для съёмок и промо-акций': '🎬',
            'Участие студентов в культурно-массовых мероприятиях (зрители)': '🎭',
            'Запросы на привлечение волонтёров': '🙋‍♀️',
            'Мероприятия краевого уровня': '🏛️',
            'Организационные вопросы': '📋',
            'Другое': '📧'
        }

        emoji = emoji_map.get(category, '📧')

        # Форматируем уверенность
        if confidence > 0.7:
            confidence_emoji = "🟢"
        elif confidence > 0.4:
            confidence_emoji = "🟡"
        else:
            confidence_emoji = "🔴"

        # Создаем сообщение с MarkdownV2
        message_parts = [
            f"{emoji} *НОВОЕ ПИСЬМО*",
            f"_Получено после запуска системы_",
            "",
            f"*📋 Тема:* {subject}",
            f"*👤 Отправитель:* {from_email}",
            f"*📅 Дата письма:* {email_date}",
            f"*🏷️ Категория:* {category} {confidence_emoji} \\({confidence:.0%}\\)",
        ]

        if has_pdf:
            message_parts.append(f"*📎 Вложения:* {pdf_count} PDF файл\\(ов\\)")

        # Добавляем извлеченную информацию
        if info and info != "Текст письма отсутствует" and info != "Ключевая информация не найдена":
            # Экранируем информацию для Markdown
            escaped_info = escape_markdown(info)

            message_parts.extend([
                "",
                f"*📋 ИЗВЛЕЧЕННАЯ ИНФОРМАЦИЯ:*",
                f"`{escaped_info}`"
            ])

        message_parts.extend([
            "",
            f"*⚡ Статус:* Письмо переслано и обработано"
        ])

        message = "\n".join(message_parts)

        # Проверяем длину
        if len(message) > 4000:
            message = message[:3997] + "..."

        return message


class EmailClassificationSystem:
    """Основной класс системы классификации"""

    def __init__(self, config):
        self.config = config
        self.start_time = config['processing']['start_time']
        self.email_processor = EmailProcessor(config)
        self.classifier = EmailClassifier(config)
        self.telegram_notifier = TelegramNotifier(config)
        self.time_manager = TimeManager()
        self.text_processor = TextProcessor()
        self.processed_count = 0
        self.error_count = 0
        self.new_emails_count = 0

    def run(self):
        """Основной цикл работы системы"""
        print("=" * 70)
        print("🚀 СИСТЕМА КЛАССИФИКАЦИИ ЭЛЕКТРОННЫХ ПИСЕМ")
        print("=" * 70)
        print(f"📧 Почта: {self.config['email']['username']}")
        print(f"📨 Пересылка на: {self.config['email']['redirect_to']}")
        print(f"🤖 Telegram: {'ВКЛ' if self.config['telegram']['bot_token'] else 'ВЫКЛ'}")
        print(f"📎 Обработка PDF: {'ДА' if PDF_SUPPORT else 'НЕТ'}")
        print(f"⏰ Время запуска: {self.time_manager.format_datetime(self.start_time)}")
        print(
            f"🎯 Обрабатывать только письма ПОСЛЕ запуска: {'ДА' if self.config['processing']['process_only_new'] else 'НЕТ'}")
        print("-" * 70)
        print("📊 КАТЕГОРИИ КЛАССИФИКАЦИИ:")
        for i, cat in enumerate(self.config['classification']['categories'], 1):
            print(f"  {i}. {cat}")
        print("-" * 70)
        print(f"🔄 Проверка каждые: {self.config['email']['check_interval']} секунд")
        print("⏹️  Для остановки: Ctrl+C")
        print("=" * 70)

        try:
            while True:
                self.process_cycle()
                time.sleep(self.config['email']['check_interval'])

        except KeyboardInterrupt:
            print(f"\n\n⏹️  СИСТЕМА ОСТАНОВЛЕНА ПОЛЬЗОВАТЕЛЕМ")
            self._print_final_statistics()
            print("=" * 70)

        except Exception as e:
            logger.error(f"❌ Критическая ошибка: {e}")
            self._print_final_statistics()

        finally:
            self.email_processor.cleanup()

    def process_cycle(self):
        """Один цикл обработки писем"""
        try:
            cycle_number = self.processed_count + 1
            logger.info(f"🔄 Цикл #{cycle_number}")
            print(f"\n🔄 Цикл #{cycle_number} - Проверка новых писем...")

            # Подключение к почте
            if not self.email_processor.connect_email():
                self.error_count += 1
                time.sleep(60)
                return

            # Получение только НОВЫХ писем (после запуска)
            new_emails = self.email_processor.get_new_emails()

            if new_emails:
                print(f"📭 Найдено новых писем (после запуска): {len(new_emails)}")

                # Обрабатываем ВСЕ найденные новые письма
                for i, email_info in enumerate(new_emails, 1):
                    print(f"📧 Обработка письма {i}/{len(new_emails)}")
                    self.process_single_email(email_info)
                    self.new_emails_count += 1

            else:
                print("📭 Новых писем (после запуска) не найдено")

            self.processed_count += 1
            self._print_cycle_statistics()

        except Exception as e:
            logger.error(f"❌ Ошибка в цикле обработки: {e}")
            self.error_count += 1

    def process_single_email(self, email_info: Dict):
        """Обработка одного нового письма"""
        from datetime import datetime
        email_id = email_info['id']
        email_date = email_info['date']
        date_str = email_info['date_str']

        try:
            logger.info(f"📧 Обработка письма {email_id.decode()} от {date_str[:25]}")

            # Получаем полное письмо
            mail_message = self.email_processor.fetch_full_email(email_id)
            if not mail_message:
                logger.error(f"❌ Не удалось получить письмо {email_id}")
                return

            # Извлечение содержимого
            content = self.email_processor.extract_email_content(mail_message)

            # Получаем объединенный текст (текст письма + текст из PDF)
            combined_text = content.get('combined_text', '')

            # Если combined_text пустой, используем обычный текст
            if not combined_text.strip():
                combined_text = content.get('text', '')

            # Добавляем текст из всех PDF вложений
            pdf_contents = content.get('pdf_contents', [])
            for pdf_data in pdf_contents:
                pdf_text = pdf_data.get('text', '')
                if pdf_text:
                    combined_text += " " + pdf_text

            logger.info(f"📄 Итоговый текст для классификации: {len(combined_text)} символов")
            logger.info(f"📎 PDF вложений: {len(pdf_contents)}")

            # Извлекаем тему письма ДО классификации
            subject = self.email_processor.decode_header(mail_message.get('Subject', ''))
            from_header = mail_message.get('From', '')
            formatted_sender = self.email_processor.format_sender_info(from_header)
            # Проверяем качество текста
            russian_chars = sum(1 for c in combined_text if 'а' <= c <= 'я' or 'А' <= c <= 'Я' or c == 'ё' or c == 'Ё')
            total_chars = len(combined_text.replace(' ', '').replace('\n', ''))

            if total_chars > 0:
                russian_ratio = russian_chars / total_chars
                logger.info(f"📊 Качество текста: {russian_chars}/{total_chars} русских букв ({russian_ratio:.1%})")

                if russian_ratio < 0.3:
                    logger.warning("⚠️  Текст содержит мало русских букв! Возможны ошибки OCR")

            # ДОБАВЛЕННЫЙ БЛОК ДЛЯ ОТЛАДКИ:
            # Сохраняем извлеченный текст в лог файл
            if len(combined_text) > 0:
                log_file = "extracted_text.log"
                try:
                    with open(log_file, 'a', encoding='utf-8') as f:
                        f.write(f"\n{'=' * 50}\n")
                        f.write(f"Время: {datetime.now()}\n")
                        f.write(f"Тема: {subject}\n")
                        f.write(f"От: {mail_message.get('From', '')}\n")
                        f.write(f"PDF файлов: {len(pdf_contents)}\n")
                        f.write(f"Длина текста: {len(combined_text)} символов\n")
                        if total_chars > 0:
                            f.write(f"Качество: {russian_ratio:.1%}\n")
                        else:
                            f.write(f"Качество: 0.0%\n")
                        f.write(f"\nПЕРВЫЕ 1000 СИМВОЛОВ ТЕКСТА:\n")
                        f.write(combined_text[:1000])
                        f.write("\n\n")
                    logger.info(f"💾 Извлеченный текст сохранен в {log_file}")
                except Exception as e:
                    logger.warning(f"⚠️ Не удалось сохранить текст в лог: {e}")
            logger.info(f"📋 ПОЛНЫЙ ТЕКСТ ПИСЬМА (первые 500 символов):")
            logger.info(f"{combined_text[:500]}")
            logger.info(f"📋 ...")
            logger.info(f"📋 ПОСЛЕДНИЕ 500 СИМВОЛОВ:")
            logger.info(f"{combined_text[-500:] if len(combined_text) > 500 else combined_text}")
            # Классификация с использованием Random Forest Classifier
            category, confidence = self.classifier.classify_email(
                combined_text,
                ""  # PDF текст уже включен в combined_text
            )
            logger.info(f"👤 Отправитель (форматированный): {formatted_sender}")
            logger.info(f"🤖 Random Forest классифицировал как: {category} (уверенность: {confidence:.1%})")

            # Извлечение важной информации
            important_info = self.classifier.text_processor.extract_important_info(
                combined_text,
                category
            )

            logger.info(f"💡 Извлеченная информация: {important_info[:100]}...")

            # Пересылка письма
            redirect_success = self.email_processor.redirect_email(mail_message)
            logger.info(f"📨 Пересылка письма: {'успешно' if redirect_success else 'ошибка'}")

            # Помечаем письмо как прочитанное
            self.email_processor.mark_email_as_seen(email_id)

            # Подготовка данных для сохранения и уведомления
            email_data = {
                'message_id': mail_message.get('Message-ID', str(email_id)),
                'subject': subject,  # Используем извлеченную тему
                'from': formatted_sender,
                'to': mail_message.get('To', ''),
                'email_date': email_date,
                'email_date_str': date_str,
                'category': category,
                'confidence': confidence,
                'has_pdf': len(pdf_contents) > 0,
                'pdf_count': len(pdf_contents),
                'pdf_text_length': sum(len(pdf.get('text', '')) for pdf in pdf_contents),
                'important_info': important_info,
                'redirect_success': redirect_success
            }

            # Отправка уведомления в Telegram
            telegram_sent = self.telegram_notifier.send_notification(email_data)
            email_data['telegram_sent'] = telegram_sent

            # Сохранение в базу данных
            self.email_processor.save_to_database(email_data)

            logger.info(f"✅ Обработано: '{subject[:40]}...' → {category}")
            print(f"  ✅ '{subject[:50]}...' → {category}")

            if pdf_contents:
                print(f"  📎 PDF файлов: {len(pdf_contents)}")

        except Exception as e:
            logger.error(f"❌ Ошибка обработки письма {email_id}: {e}", exc_info=True)
            print(f"  ❌ Ошибка обработки письма: {e}")

    def _print_cycle_statistics(self):
        """Вывод статистики цикла"""
        stats = {
            'Циклов': self.processed_count,
            'Новых писем': self.new_emails_count,
            'Ошибок': self.error_count,
            # Убрали 'Пропущено': self.skipped_emails_count
        }

        stats_str = " | ".join([f"{k}: {v}" for k, v in stats.items()])
        print(f"\n📊 {stats_str}")
        print("-" * 50)

    def _print_final_statistics(self):
        """Вывод итоговой статистики"""
        print(f"\n📈 ИТОГОВАЯ СТАТИСТИКА:")
        print(f"   Запуск системы: {self.time_manager.format_datetime(self.start_time)}")
        print(f"   Остановка системы: {self.time_manager.format_datetime(datetime.now(timezone.utc))}")
        print(f"   Всего циклов проверки: {self.processed_count}")
        print(f"   Обработано новых писем: {self.new_emails_count}")
        # Убрали строку о пропущенных письмах
        # print(f"   Пропущено писем (до запуска): {self.skipped_emails_count}")
        print(f"   Ошибок обработки: {self.error_count}")

        if self.processed_count > 0:
            success_rate = ((self.processed_count - self.error_count) / self.processed_count) * 100
            print(f"   Успешность циклов: {success_rate:.1f}%")

def main():
    """Точка входа в программу"""
    try:
        system = EmailClassificationSystem(CONFIG)
        system.run()

    except Exception as e:
        logger.error(f"❌ Фатальная ошибка: {e}")
        print(f"\n❌ Программа завершена с ошибкой: {e}")
        input("Нажмите Enter для выхода...")


if __name__ == "__main__":
    main()