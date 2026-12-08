/// Typed API exceptions mapped from FastAPI HTTP responses and network failures.
library;

sealed class ApiException implements Exception {
  const ApiException(this.message, {this.statusCode});

  final String message;
  final int? statusCode;

  @override
  String toString() => message;
}

final class UnauthorizedException extends ApiException {
  const UnauthorizedException(super.message) : super(statusCode: 401);
}

final class ConflictException extends ApiException {
  const ConflictException(super.message) : super(statusCode: 409);
}

final class ServiceUnavailableException extends ApiException {
  const ServiceUnavailableException(super.message) : super(statusCode: 503);
}

final class BadRequestException extends ApiException {
  const BadRequestException(super.message, {super.statusCode});
}

final class NotFoundException extends ApiException {
  const NotFoundException(super.message) : super(statusCode: 404);
}

final class NetworkException extends ApiException {
  const NetworkException(super.message, {super.statusCode});
}
