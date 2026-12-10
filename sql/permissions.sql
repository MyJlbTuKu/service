-- Run as root after schema.sql and module3.sql.
-- If MYSQL_USER changes, replace repair_app in all lines below.
REVOKE ALL PRIVILEGES ON repair_db.* FROM 'repair_app'@'%';
GRANT SELECT ON repair_db.* TO 'repair_app'@'%';
GRANT INSERT ON repair_db.users TO 'repair_app'@'%';
GRANT INSERT, UPDATE ON repair_db.requests TO 'repair_app'@'%';
GRANT INSERT ON repair_db.comments TO 'repair_app'@'%';
GRANT INSERT ON repair_db.request_parts TO 'repair_app'@'%';
GRANT INSERT ON repair_db.request_assistants TO 'repair_app'@'%';
GRANT INSERT ON repair_db.deadline_changes TO 'repair_app'@'%';
GRANT INSERT, UPDATE ON repair_db.notifications TO 'repair_app'@'%';
SHOW GRANTS FOR 'repair_app'@'%';

