"""Восстановление процесса по журналу событий.
Запуск:  pip install pandas numpy
         python3 discover.py students.csv        (результаты создаются рядом со скриптом)
Схема (schema.png) нарисована вручную; скрипт проверяет, что её переходы совпадают с журналом."""
import sys, subprocess, shutil, os
from collections import Counter
import pandas as pd, numpy as np

SRC = sys.argv[1] if len(sys.argv) > 1 else 'students.csv'
OUT = os.path.dirname(os.path.abspath(__file__))

# 1. Загрузка и упорядочивание: внутри экземпляра - по числовому EventIndex
df = pd.read_csv(SRC, encoding='utf-8-sig')
df = df.sort_values(['ProcessInstanceId', 'EventIndex']).reset_index(drop=True)
N = df.ProcessInstanceId.nunique()
print('строк:', len(df), '| экземпляров:', N)

# 2. Проверки качества
print('EventIndex 1..n без пропусков:',
      df.groupby('ProcessInstanceId').EventIndex.apply(lambda s: (s.values == np.arange(1, len(s) + 1)).all()).all())
ts = pd.to_datetime(df.Timestamp, utc=True)
print('время не убывает внутри экземпляра:',
      (ts.groupby(df.ProcessInstanceId).diff().dt.total_seconds().dropna() >= 0).all())
print('начало:', df.groupby('ProcessInstanceId').first().ActivityName.value_counts().to_dict())
print('конец :', df.groupby('ProcessInstanceId').last().ActivityName.value_counts().to_dict())
print('\nактивности / тип / роль / результат:')
print(df.groupby(['ActivityName', 'EventType', 'Role', 'Result'], dropna=False).size().to_string())

# 3. Полные варианты (последовательность названий активностей, повторы сохраняются)
routes = df.groupby('ProcessInstanceId').ActivityName.apply(lambda s: ' > '.join(s))
vc = routes.value_counts()
variants = pd.DataFrame({'Variant': [f'V{i}' for i in range(1, len(vc) + 1)],
                         'Route': vc.index, 'NumberOfCases': vc.values,
                         'Share': (vc.values / N).round(4)})
variants.to_csv(f'{OUT}/variants.csv', index=False, encoding='utf-8')
print('\nвариантов:', len(variants), '| сумма долей:', variants.Share.sum())
print(variants.to_string())

# 4. Граф непосредственно следующих активностей (DFG)
pairs = Counter()
for _, s in df.groupby('ProcessInstanceId').ActivityName:
    l = list(s)
    pairs.update(zip(l, l[1:]))
tr = pd.DataFrame([(a, b) for (a, b) in pairs], columns=['SourceActivity', 'TargetActivity'])
tr.to_csv(f'{OUT}/student_transitions.csv', index=False, encoding='utf-8')
print('\nпереходы (частота):')
for (a, b), c in sorted(pairs.items(), key=lambda x: -x[1]): print(f'{c:5d}  {a} -> {b}')

# 5. Развилки: результат решения и сумма
print('\nпервое решение руководителя:',
      df[df.ActivityName == 'Согласование руководителем'].groupby('ProcessInstanceId').first().Result.value_counts().to_dict())
print('число решений руководителя в экземпляре:',
      df[df.ActivityName == 'Согласование руководителем'].groupby('ProcessInstanceId').size().value_counts().to_dict())
amt = df.drop_duplicates('ProcessInstanceId').set_index('ProcessInstanceId').Amount
done = set(df[df.ActivityName == 'Заявка выполнена'].ProcessInstanceId)
has_dir = set(df[df.ActivityName == 'Дополнительное согласование'].ProcessInstanceId)
a_done = amt.loc[list(done)]
print('выполненные С доп. согласованием: мин. сумма', a_done[a_done.index.isin(has_dir)].min(),
      '| БЕЗ него: макс. сумма', a_done[~a_done.index.isin(has_dir)].max())

# 6. (Необязательно) сколько маршрутов допускает граф переходов по сравнению с наблюдаемыми
succ = {}
for a, b in pairs: succ.setdefault(a, []).append(b)
terminal = {'Заявка выполнена', 'Заявка отклонена', 'Заявка отменена'}
def count_paths(maxlen):
    res, stack = 0, [('Регистрация заявки', 1)]
    while stack:
        node, l = stack.pop()
        if node in terminal: res += 1; continue
        if l >= maxlen: continue
        for nx in succ.get(node, []): stack.append((nx, l + 1))
    return res
print('\nДопустимых графом маршрутов длиной <= L событий (наблюдалось', len(variants), '):')
for L in (10, 14, 18, 22): print(f'  L={L}: {count_paths(L)}')

# 7. Проверка: рёбра ручной схемы (schema.png) совпадают с наблюдаемыми переходами журнала
R, C, M, W, B, D, E = ('Регистрация заявки', 'Первичная проверка', 'Согласование руководителем',
                       'Доработка заявки', 'Проверка бюджета', 'Дополнительное согласование', 'Исполнение закупки')
OK, REJ, CAN = 'Заявка выполнена', 'Заявка отклонена', 'Заявка отменена'
on_scheme = {(R, C), (C, M), (C, REJ), (M, B), (M, W), (M, REJ), (M, CAN), (W, C), (B, D), (B, E), (D, E), (E, OK)}
assert on_scheme == set(pairs), 'схема не совпадает с наблюдаемыми переходами'
print('\nпереходы схемы совпадают с журналом:', len(on_scheme))
