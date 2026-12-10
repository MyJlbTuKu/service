USE repair_db;
INSERT INTO roles (code, name) VALUES ('manager','Менеджер');
ALTER TABLE requests ADD COLUMN due_at DATETIME NULL;
CREATE TABLE request_assistants (
  request_id INT NOT NULL,
  master_id INT NOT NULL,
  assigned_by INT NOT NULL,
  PRIMARY KEY (request_id, master_id),
  FOREIGN KEY (request_id) REFERENCES requests(id),
  FOREIGN KEY (master_id) REFERENCES users(id),
  FOREIGN KEY (assigned_by) REFERENCES users(id)
);
CREATE TABLE deadline_changes (
  id INT AUTO_INCREMENT PRIMARY KEY,
  request_id INT NOT NULL,
  manager_id INT NOT NULL,
  old_due_at DATETIME NOT NULL,
  new_due_at DATETIME NOT NULL,
  agreement_note TEXT NOT NULL,
  changed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (request_id) REFERENCES requests(id),
  FOREIGN KEY (manager_id) REFERENCES users(id),
  CHECK (new_due_at > old_due_at)
);
