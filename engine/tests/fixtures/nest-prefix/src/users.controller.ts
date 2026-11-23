import { Controller, Get } from '@nestjs/common';
import { ROUTES } from './constants';

@Controller(ROUTES.users)
export class UsersController {
  @Get(':id')
  findOne() {
    return {};
  }
}
