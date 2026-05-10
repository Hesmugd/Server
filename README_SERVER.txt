WORKCATEGOR CENTRAL VIBER SERVER WITH CHAT ADMIN

Это исправленная версия:
- один твой Railway-сервер
- много клиентов
- Viber webhook для каждого клиента
- EXE-панель для клиента
- /admin прямо внутри Viber-чата владельца

ENV на Railway:
ADMIN_PASSWORD=любой_сложный_пароль
PUBLIC_BASE_URL=https://твой-домен.up.railway.app

Админка сервера:
https://твой-домен.up.railway.app/admin?password=ТВОЙ_ADMIN_PASSWORD

При создании клиента обязательно указать:
- name
- viber_token
- owner_viber_id
- countries

owner_viber_id нужен для /admin внутри Viber.
Если owner_viber_id пустой — /admin в Viber не откроется.

Что есть в Viber /admin:
- Додати вакансію
- Список вакансій
- Видалити вакансію
- Підтримка
- Відповісти користувачу
- В меню
