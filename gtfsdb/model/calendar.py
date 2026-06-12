import datetime
import logging
import time

from sqlalchemy import Column, Index
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import relationship
from sqlalchemy.types import Date, SmallInteger, Integer, String

from gtfsdb import config
from gtfsdb.model.base import Base


__all__ = ['Calendar', 'CalendarDate', 'UniversalCalendar']


log = logging.getLogger(__name__)


class Calendar(Base):
    datasource = config.DATASOURCE_GTFS
    filename = 'calendar.txt'

    __tablename__ = 'calendar'
    __table_args__ = (Index('calendar_ix1', 'start_date', 'end_date'),)

    service_id = Column(String(255), primary_key=True, index=True, nullable=False)
    monday = Column(SmallInteger, nullable=False)
    tuesday = Column(SmallInteger, nullable=False)
    wednesday = Column(SmallInteger, nullable=False)
    thursday = Column(SmallInteger, nullable=False)
    friday = Column(SmallInteger, nullable=False)
    saturday = Column(SmallInteger, nullable=False)
    sunday = Column(SmallInteger, nullable=False)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)
    service_name = Column(String(255))  # Trillium extension, a human-readable name for the calendar.

    def weekday_list(self):
        weekday_dict = dict(monday=0, tuesday=1, wednesday=2, thursday=3, friday=4, saturday=5, sunday=6)
        item_func = weekday_dict.iteritems if hasattr(weekday_dict, 'iteritems') else weekday_dict.items
        return [v for k, v in item_func() if getattr(self, k)]

    def to_date_list(self, ignore_past_dates=config.DEFAULT_IGNORE_PAST_DATES,
                     max_future_days=config.DEFAULT_MAX_CALENDAR_FUTURE_DAYS):
        """
        Expand this calendar row into one dict per active service date.
        The range is clamped so feeds with effectively unbounded calendars
        (e.g. end_date of 9999-12-31) don't expand into millions of rows;
        with ignore_past_dates, dates before today are skipped entirely.
        """
        today = datetime.date.today()
        range_start = max(self.start_date, today) if ignore_past_dates else self.start_date
        range_end = min(self.end_date, today + datetime.timedelta(days=max_future_days))

        date_list = []
        weekdays = self.weekday_list()
        diff = range_end - range_start
        for i in range(diff.days + 1):
            d = range_start + datetime.timedelta(days=i)
            if d.weekday() in weekdays:
                date_list.append(dict(service_id=self.service_id, date=d))
        return date_list


class CalendarDate(Base):
    datasource = config.DATASOURCE_GTFS
    filename = 'calendar_dates.txt'

    __tablename__ = 'calendar_dates'

    service_id = Column(String(255), primary_key=True, index=True, nullable=False)
    date = Column(Date, primary_key=True, index=True, nullable=False)
    exception_type = Column(Integer, nullable=False)

    @hybrid_property
    def is_addition(self):
        return self.exception_type == 1

    @hybrid_property
    def is_removal(self):
        return self.exception_type == 2


class UniversalCalendar(Base):
    datasource = config.DATASOURCE_DERIVED
    __tablename__ = 'universal_calendar'

    service_id = Column(String(255), primary_key=True, index=True, nullable=False)
    date = Column(Date, primary_key=True, index=True, nullable=False)

    trips = relationship(
        'Trip',
        primaryjoin='UniversalCalendar.service_id==Trip.service_id',
        foreign_keys='(UniversalCalendar.service_id)',
        uselist=True, viewonly=True)

    @classmethod
    def load(cls, db, **kwargs):
        """
        Resolve the calendar expansion plus calendar_dates additions/removals in
        memory first, then bulk-insert the final rows in batches. This avoids the
        old per-exception MERGE/DELETE round trips against the database, which
        dominated load time for feeds with many calendar_dates entries.
        """
        start_time = time.time()
        ignore_past_dates = kwargs.get('ignore_past_dates', config.DEFAULT_IGNORE_PAST_DATES)
        max_future_days = kwargs.get('max_future_days', config.DEFAULT_MAX_CALENDAR_FUTURE_DAYS)
        batch_size = kwargs.get('batch_size', config.DEFAULT_BATCH_SIZE)
        today = datetime.date.today()
        horizon = today + datetime.timedelta(days=max_future_days)
        session = db.session

        service_dates = set()
        for c in session.query(Calendar):
            for row in c.to_date_list(ignore_past_dates=ignore_past_dates, max_future_days=max_future_days):
                service_dates.add((row['service_id'], row['date']))

        for calendar_date in session.query(CalendarDate):
            if ignore_past_dates and calendar_date.date < today:
                continue
            if calendar_date.date > horizon:
                continue
            key = (calendar_date.service_id, calendar_date.date)
            if calendar_date.is_addition:
                service_dates.add(key)
            if calendar_date.is_removal:
                service_dates.discard(key)

        rows = [dict(service_id=service_id, date=date) for service_id, date in sorted(service_dates)]
        for i in range(0, len(rows), batch_size):
            session.execute(cls.__table__.insert(), rows[i:i + batch_size])
        session.commit()
        process_time = time.time() - start_time
        log.debug('{0}.load ({1:.0f} seconds)'.format(cls.__name__, process_time))
