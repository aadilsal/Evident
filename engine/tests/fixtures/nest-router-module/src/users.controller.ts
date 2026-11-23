import { Controller, Get } from '@nestjs/common';

@Controller()
export class UsersController {
  @Get(':id')
  one() {
    return {};
  }
}
