Future<void> loadStock() async {
  await dio.get('/api/v1/stock');
  await dio.post('/api/v1/books', data: book);
  await dio.get('/api/v1/books/$bookId');
}
