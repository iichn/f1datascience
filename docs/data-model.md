# Концептуальная модель данных

Это модель связей для объяснения аналитики, а не утверждение о созданной реляционной БД.
В текущей реализации MongoDB хранит денормализованные документы телеметрии;
исходные таблицы кругов, результатов, погоды и статусов сохранены отдельными CSV.

```mermaid
erDiagram
    SESSION ||--o{ DRIVER_SESSION : contains
    DRIVER_SESSION ||--o{ LAP : completes
    LAP ||--o{ TELEMETRY_SAMPLE : contains
    SESSION ||--o{ WEATHER_SAMPLE : observes
    SESSION {
        int Year PK
        int Round PK
        string SessionType PK
        string GrandPrix
    }
    DRIVER_SESSION {
        int Year PK
        int Round PK
        string SessionType PK
        string Driver PK
        string Team
        double GridPosition
        double FinalPosition
    }
    LAP {
        int Year PK
        int Round PK
        string SessionType PK
        string Driver PK
        int LapNumber PK
        double LapTimeSec
        string Compound
        double TyreLife
        bool IsAccurate
        bool Deleted
    }
    TELEMETRY_SAMPLE {
        string SessionIdentity PK
        string Driver PK
        int LapNumber PK
        string SessionTime PK
        double Speed
        double RPM
        double Throttle
        bool Brake
        double Distance
    }
    WEATHER_SAMPLE {
        string SessionIdentity PK
        string Time PK
        double AirTemp
        double TrackTemp
        bool Rainfall
    }
```

Ключ сессии — год, номер этапа и тип R/Q. Номер этапа восстановим из реестра и имени
выгрузки; в плоском CSV вместо него повторяются год, название Гран-при и тип сессии.
Для проверки дубликатов использован ключ сессии + Driver + LapNumber + SessionTime.
Отсутствие дубликатов по этому ключу не доказывает физическую точность измерений.

Погода связана с сессией по времени. Для прогноза используются лишь наблюдения до
завершения собственного 15-го круга. Средняя погода за всю сессию сохранена только
для воспроизведения исходного варианта и не используется в исправленном прогнозе.

[Реальная запись](../reports/defense/sample_record.json) и
[проверенный запрос](../bin/demo_spark_check.py) дают конкретные примеры представления данных.
