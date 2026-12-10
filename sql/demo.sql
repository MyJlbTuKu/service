-- Optional. Run once in Workbench after python seed_users.py --demo.
-- These records are fictional and demonstrate the report (2 completed, average 3 h).
USE repair_db;
START TRANSACTION;
SET @demo_client = (SELECT id FROM users WHERE login='demo_client');
SET @demo_master = (SELECT id FROM users WHERE login='demo_master');
SET @model = (SELECT MIN(id) FROM equipment_models);
SET @fault = (SELECT id FROM fault_types WHERE name='Не включается');
SET @ready = (SELECT id FROM statuses WHERE code='ready');
SET @in_progress = (SELECT id FROM statuses WHERE code='in_progress');
INSERT INTO requests
  (request_number, created_at, model_id, client_id, master_id, status_id, fault_type_id,
   description, priority, repair_started_at, completed_at, due_at, work_report)
VALUES
  ('DEMO-101', NOW()-INTERVAL 1 DAY, @model, @demo_client, @demo_master, @ready, @fault,
   'Холодильник не включается после перебоя питания.', 'normal', NOW()-INTERVAL 23 HOUR,
   NOW()-INTERVAL 22 HOUR, NULL, 'Заменено реле запуска. Проверено включение.'),
  ('DEMO-102', NOW()-INTERVAL 2 DAY, @model, @demo_client, @demo_master, @ready, @fault,
   'Устройство не реагирует на кнопку питания.', 'normal', NOW()-INTERVAL 47 HOUR,
   NOW()-INTERVAL 44 HOUR, NULL, 'Восстановлен контакт питания. Выполнена диагностика.'),
  ('DEMO-103', NOW()-INTERVAL 3 DAY, @model, @demo_client, @demo_master, @in_progress, @fault,
   'Компрессор не запускается. Требуется дополнительная диагностика.', 'high',
   NOW()-INTERVAL 2 DAY, NULL, NOW()-INTERVAL 1 DAY, NULL);
INSERT INTO comments (request_id, author_id, body)
SELECT id, @demo_master, 'Требуется помощь: проверить компрессор под нагрузкой.'
FROM requests WHERE request_number='DEMO-103';
INSERT INTO notifications (request_id, recipient_id, message)
SELECT r.id, u.id, 'Требуется помощь по заявке № DEMO-103.'
FROM requests r JOIN users u ON u.login='demo_manager' WHERE r.request_number='DEMO-103';
INSERT INTO request_parts (request_id, name, quantity)
SELECT id, 'Реле запуска', 1 FROM requests WHERE request_number='DEMO-101';
COMMIT;

