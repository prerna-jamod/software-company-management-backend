
from urllib.parse import urlsplit
from rest_framework.pagination import PageNumberPagination


class EmployeePagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_next_link(self):
        link = super().get_next_link()
        return self.get_relative_link(link)

    def get_previous_link(self):
        link = super().get_previous_link()
        return self.get_relative_link(link)

    def get_relative_link(self, link):
        if not link:
            return None

        parsed_url = urlsplit(link)

        return parsed_url.path + (
            f"?{parsed_url.query}" if parsed_url.query else ""
        )
