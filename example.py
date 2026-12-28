"""발표 실습용 주문 검색 예제."""


def search(orders, query):
    return [item for item in orders if query in item["name"]]


if __name__ == "__main__":
    orders = [{"name": "연필", "number": "101"}, {"name": "연필", "number": "102"}]
    print(search(orders, "102"))
