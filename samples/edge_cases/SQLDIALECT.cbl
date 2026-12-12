      *================================================================*
      * EDGE CASE: SQLDIALECT.cbl                                      *
      * CONTAINS EMBEDDED EXEC SQL BLOCK FLAGGED FOR PARTIAL SUPPORT   *
      *================================================================*
       IDENTIFICATION DIVISION.
       PROGRAM-ID. SQLDIALECT.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-CUST-ID                  PIC X(10).
       01  WS-CUST-STATUS              PIC X(01).
       PROCEDURE DIVISION.
       0000-MAIN SECTION.
       0100-FETCH-SQL.
           EXEC SQL
               SELECT STATUS INTO :WS-CUST-STATUS
               FROM CUSTOMER_TBL
               WHERE CUST_ID = :WS-CUST-ID
           END-EXEC.
           STOP RUN.
