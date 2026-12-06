-- =====================================================================
-- 高校教务选课管理系统 数据库模式定义（openGauss 5.0）
-- 由应用启动时自动执行，全部为幂等 DDL，可重复运行
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. 基础数据表（教材大学数据库模型 + 扩展）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS department (
    dept_name   VARCHAR(32)  PRIMARY KEY,
    building    VARCHAR(32),
    budget      NUMERIC(12,2) CHECK (budget >= 0)
);

CREATE TABLE IF NOT EXISTS student (
    id          VARCHAR(12)  PRIMARY KEY,
    name        VARCHAR(32)  NOT NULL,
    dept_name   VARCHAR(32)  REFERENCES department (dept_name),
    tot_cred    NUMERIC(4,1) DEFAULT 0 CHECK (tot_cred >= 0),
    grade_year  SMALLINT     CHECK (grade_year BETWEEN 2000 AND 2100)
);

CREATE TABLE IF NOT EXISTS instructor (
    id          VARCHAR(12)  PRIMARY KEY,
    name        VARCHAR(32)  NOT NULL,
    dept_name   VARCHAR(32)  REFERENCES department (dept_name),
    salary      NUMERIC(10,2) CHECK (salary >= 0),
    title       VARCHAR(16)
);

CREATE TABLE IF NOT EXISTS course (
    course_id   VARCHAR(16)  PRIMARY KEY,
    title       VARCHAR(64)  NOT NULL,
    dept_name   VARCHAR(32)  REFERENCES department (dept_name),
    credits     NUMERIC(3,1) NOT NULL CHECK (credits > 0 AND credits <= 10)
);

CREATE TABLE IF NOT EXISTS classroom (
    building      VARCHAR(32),
    room_number   VARCHAR(8),
    capacity      SMALLINT CHECK (capacity > 0),
    PRIMARY KEY (building, room_number)
);

CREATE TABLE IF NOT EXISTS time_slot (
    time_slot_id  VARCHAR(8) PRIMARY KEY,
    day           VARCHAR(3) NOT NULL CHECK (day IN ('Mon','Tue','Wed','Thu','Fri')),
    start_hr      SMALLINT NOT NULL CHECK (start_hr BETWEEN 0 AND 23),
    start_min     SMALLINT NOT NULL CHECK (start_min BETWEEN 0 AND 59),
    end_hr        SMALLINT NOT NULL CHECK (end_hr BETWEEN 0 AND 23),
    end_min       SMALLINT NOT NULL CHECK (end_min BETWEEN 0 AND 59)
);

CREATE TABLE IF NOT EXISTS section (
    course_id     VARCHAR(16) NOT NULL REFERENCES course (course_id),
    sec_id        VARCHAR(8)  NOT NULL,
    semester      VARCHAR(8)  NOT NULL CHECK (semester IN ('Spring','Summer','Fall','Winter')),
    year          SMALLINT    NOT NULL CHECK (year BETWEEN 2000 AND 2100),
    building      VARCHAR(32),
    room_number   VARCHAR(8),
    time_slot_id  VARCHAR(8) REFERENCES time_slot (time_slot_id),
    capacity      SMALLINT    DEFAULT 60 CHECK (capacity > 0),
    PRIMARY KEY (course_id, sec_id, semester, year),
    CONSTRAINT fk_section_room FOREIGN KEY (building, room_number)
        REFERENCES classroom (building, room_number)
);

CREATE TABLE IF NOT EXISTS teaches (
    id            VARCHAR(12) NOT NULL REFERENCES instructor (id),
    course_id     VARCHAR(16) NOT NULL,
    sec_id        VARCHAR(8)  NOT NULL,
    semester      VARCHAR(8)  NOT NULL,
    year          SMALLINT    NOT NULL,
    PRIMARY KEY (id, course_id, sec_id, semester, year),
    CONSTRAINT fk_teaches_section FOREIGN KEY (course_id, sec_id, semester, year)
        REFERENCES section (course_id, sec_id, semester, year) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS takes (
    id            VARCHAR(12) NOT NULL REFERENCES student (id),
    course_id     VARCHAR(16) NOT NULL,
    sec_id        VARCHAR(8)  NOT NULL,
    semester      VARCHAR(8)  NOT NULL,
    year          SMALLINT    NOT NULL,
    grade         VARCHAR(2),
    PRIMARY KEY (id, course_id, sec_id, semester, year),
    CONSTRAINT fk_takes_section FOREIGN KEY (course_id, sec_id, semester, year)
        REFERENCES section (course_id, sec_id, semester, year) ON DELETE CASCADE,
    CONSTRAINT chk_takes_grade CHECK (grade IN
        ('A+','A','A-','B+','B','B-','C+','C','C-','D+','D','F','P','NP'))
);

-- ---------------------------------------------------------------------
-- 2. 应用支撑表：账号与审计日志
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app_user (
    user_id        SERIAL       PRIMARY KEY,
    username       VARCHAR(32)  NOT NULL UNIQUE,
    password_hash  VARCHAR(255) NOT NULL,
    role_code      VARCHAR(8)   NOT NULL CHECK (role_code IN ('student','teacher','admin')),
    ref_id         VARCHAR(12),
    display_name   VARCHAR(32),
    created_at     TIMESTAMP    DEFAULT CURRENT_TIMESTAMP,
    last_login     TIMESTAMP
);

CREATE TABLE IF NOT EXISTS audit_log (
    log_id       BIGSERIAL    PRIMARY KEY,
    username     VARCHAR(32),
    action_desc  VARCHAR(64)  NOT NULL,
    detail       VARCHAR(500),
    client_ip    VARCHAR(64),
    created_at   TIMESTAMP    DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------------
-- 3. 索引
-- ---------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_takes_student   ON takes (id, semester, year);
CREATE INDEX IF NOT EXISTS idx_takes_section   ON takes (course_id, sec_id, semester, year);
CREATE INDEX IF NOT EXISTS idx_teaches_teacher ON teaches (id, semester, year);
CREATE INDEX IF NOT EXISTS idx_audit_time      ON audit_log (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_section_term    ON section (semester, year);

-- ---------------------------------------------------------------------
-- 4. 函数：成绩绩点换算（4.0 制）
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_grade_point(p_grade VARCHAR)
RETURNS NUMERIC AS $$
BEGIN
    RETURN CASE p_grade
        WHEN 'A+' THEN 4.0 WHEN 'A'  THEN 4.0 WHEN 'A-' THEN 3.7
        WHEN 'B+' THEN 3.3 WHEN 'B'  THEN 3.0 WHEN 'B-' THEN 2.7
        WHEN 'C+' THEN 2.3 WHEN 'C'  THEN 2.0 WHEN 'C-' THEN 1.7
        WHEN 'D+' THEN 1.3 WHEN 'D'  THEN 1.0 WHEN 'F'  THEN 0.0
        ELSE NULL
    END;
END;
$$ LANGUAGE plpgsql IMMUTABLE;

-- ---------------------------------------------------------------------
-- 5. 触发器：选课前的容量校验与时间冲突校验
-- ---------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_takes_before_insert()
RETURNS TRIGGER AS $$
DECLARE
    v_capacity  SMALLINT;
    v_enrolled  INTEGER;
    v_conflict  INTEGER;
    v_graded    INTEGER;
BEGIN
    -- 行级锁，防止并发选课导致超额
    SELECT capacity INTO v_capacity
      FROM section
     WHERE course_id = NEW.course_id AND sec_id = NEW.sec_id
       AND semester = NEW.semester AND year = NEW.year
       FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION '课程段不存在：% % % %',
            NEW.course_id, NEW.sec_id, NEW.semester, NEW.year;
    END IF;

    SELECT count(*) INTO v_enrolled
      FROM takes
     WHERE course_id = NEW.course_id AND sec_id = NEW.sec_id
       AND semester = NEW.semester AND year = NEW.year;

    IF v_enrolled >= v_capacity THEN
        RAISE EXCEPTION '选课失败：该课程段已满（容量 %）', v_capacity;
    END IF;

    -- 同一学期同一时段冲突检测
    SELECT count(*) INTO v_conflict
      FROM takes t
      JOIN section s2
        ON s2.course_id = t.course_id AND s2.sec_id = t.sec_id
       AND s2.semester = t.semester AND s2.year = t.year
      JOIN section s1
        ON s1.course_id = NEW.course_id AND s1.sec_id = NEW.sec_id
       AND s1.semester = NEW.semester AND s1.year = NEW.year
     WHERE t.id = NEW.id
       AND s2.semester = s1.semester AND s2.year = s1.year
       AND s2.time_slot_id IS NOT NULL
       AND s2.time_slot_id = s1.time_slot_id;

    IF v_conflict > 0 THEN
        RAISE EXCEPTION '选课失败：与已选课程上课时间冲突';
    END IF;

    -- 已出成绩的课程不允许重复选课
    SELECT count(*) INTO v_graded
      FROM takes
     WHERE id = NEW.id AND course_id = NEW.course_id
       AND semester = NEW.semester AND year = NEW.year AND grade IS NOT NULL;

    IF v_graded > 0 THEN
        RAISE EXCEPTION '选课失败：该课程已录入成绩';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_takes_before_insert ON takes;
CREATE TRIGGER trg_takes_before_insert
    BEFORE INSERT ON takes
    FOR EACH ROW EXECUTE PROCEDURE fn_takes_before_insert();

-- ---------------------------------------------------------------------
-- 6. 视图：学生 GPA、课程段统计、院系统计
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_student_gpa AS
SELECT s.id                                AS student_id,
       s.name                              AS student_name,
       s.dept_name,
       count(t.grade)                      AS graded_courses,
       coalesce(sum(c.credits), 0)         AS graded_credits,
       round(sum(fn_grade_point(t.grade) * c.credits)
             / nullif(sum(c.credits), 0), 2) AS gpa
  FROM student s
  LEFT JOIN takes  t ON t.id = s.id AND t.grade IS NOT NULL
  LEFT JOIN course c ON c.course_id = t.course_id
 GROUP BY s.id, s.name, s.dept_name;

CREATE OR REPLACE VIEW v_section_stat AS
SELECT sec.course_id,
       sec.sec_id,
       sec.semester,
       sec.year,
       c.title,
       c.credits,
       c.dept_name,
       sec.capacity,
       sec.building,
       sec.room_number,
       sec.time_slot_id,
       count(t.id)                          AS enrolled,
       round(avg(fn_grade_point(t.grade)), 2) AS avg_gp,
       string_agg(DISTINCT i.name, ', ')    AS teachers
  FROM section sec
  JOIN course c ON c.course_id = sec.course_id
  LEFT JOIN takes t
    ON t.course_id = sec.course_id AND t.sec_id = sec.sec_id
   AND t.semester = sec.semester AND t.year = sec.year
  LEFT JOIN teaches te
    ON te.course_id = sec.course_id AND te.sec_id = sec.sec_id
   AND te.semester = sec.semester AND te.year = sec.year
  LEFT JOIN instructor i ON i.id = te.id
 GROUP BY sec.course_id, sec.sec_id, sec.semester, sec.year,
          c.title, c.credits, c.dept_name, sec.capacity,
          sec.building, sec.room_number, sec.time_slot_id;

CREATE OR REPLACE VIEW v_dept_stat AS
SELECT d.dept_name,
       d.building,
       count(DISTINCT s.id)       AS student_count,
       count(DISTINCT i.id)       AS teacher_count,
       count(DISTINCT c.course_id) AS course_count
  FROM department d
  LEFT JOIN student    s ON s.dept_name = d.dept_name
  LEFT JOIN instructor i ON i.dept_name = d.dept_name
  LEFT JOIN course     c ON c.dept_name = d.dept_name
 GROUP BY d.dept_name, d.building;

-- ---------------------------------------------------------------------
-- 7. 注释（便于数据库文档与答辩展示）
-- ---------------------------------------------------------------------
COMMENT ON TABLE takes IS '学生选课与成绩表';
COMMENT ON TABLE section IS '课程段（某学期开设的一个教学班）';
COMMENT ON TABLE app_user IS '系统登录账号';
COMMENT ON COLUMN app_user.role_code IS '角色：student/teacher/admin';
COMMENT ON VIEW v_student_gpa IS '学生加权平均绩点视图';
COMMENT ON VIEW v_section_stat IS '课程段选课人数与成绩统计视图';
